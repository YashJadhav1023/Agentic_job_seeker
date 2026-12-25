"""B46 review fixes: H2 / M3 (remote rule), M1 (LinkedIn location check), M2 (approved card = open job), geoId."""
from __future__ import annotations

import pytest

import autopilot
from test_b46_sends import OWNER, li_bot  # noqa: F401 - pytest fixture


# ---------------------------------------------------------------- H2: remote jobs open to India still match
@pytest.mark.parametrize("location", [
    "Remote - EMEA/APAC",
    "Remote (US, APAC)",
    "APAC / EMEA Remote",
    "Bengaluru / Singapore - Remote",
    "India (Remote)",
    "APAC - Remote",
    "Worldwide",
    "Remote",
])
def test_remote_open_to_india_matches(location):
    assert autopilot.location_mismatch(OWNER, {"location": location}) == ""


def test_skip_foreign_remote_keeps_apac_job_ready():
    import core
    with core.db() as db:
        jid = db.execute("INSERT INTO jobs(source,url,title,company,location,status,score,matched,found_at) VALUES"
                         "('linkedin','https://www.linkedin.com/jobs/view/9','DevOps Engineer','Acme',"
                         "'Remote (US, APAC)','scored',90,'[]','2026-12-25T00:00:00')").lastrowid
    autopilot.skip_foreign_remote(OWNER)
    with core.db() as db:
        assert db.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()["status"] == "scored"


# ---------------------------------------------------------------- M3: remote jobs for other countries are refused
@pytest.mark.parametrize("location,mode", [
    ("Remote - Cyprus", ""),
    ("Remote - Europe", ""),
    ("Remote - UAE", ""),
    ("Remote - Switzerland", ""),
    ("Remote - Israel", ""),
    ("Remote, TX", ""),
    ("Work From Home - Mexico", ""),
    ("Mexico", "remote"),
])
def test_remote_for_another_country_is_refused(location, mode):
    reason = autopilot.location_mismatch(OWNER, {"location": location, "work_mode": mode})
    assert reason.startswith("Only for people in ") or reason == "Not open to people in India", reason


# ---------------------------------------------------------------- M1: LinkedIn card location check
@pytest.mark.parametrize("location", ["Greater Bengaluru Area", "Bengaluru", "APAC (Remote)",
                                      "Bengaluru, Karnataka, India (Hybrid)"])
def test_linkedin_location_check_accepts_indian_and_apac_cards(li_bot, monkeypatch, location):
    import core
    monkeypatch.setattr(core, "load_profile", lambda: OWNER)
    assert li_bot.location_skip(location) == ""


@pytest.mark.parametrize("location", ["Cyprus (Remote)", "Utrecht, Netherlands (Hybrid)", "London, UK", ""])
def test_linkedin_location_check_still_skips_foreign_cards(li_bot, monkeypatch, location):
    import core
    monkeypatch.setattr(core, "load_profile", lambda: OWNER)
    assert li_bot.location_skip(location)


# ---------------------------------------------------------------- M2: the open job must be the approved card
class _Btn:
    text = "Easy Apply"

    def is_displayed(self):
        return True

    def is_enabled(self):
        return True


class _Card:
    text = "DevOps Engineer\nAcme\nPune, Maharashtra, India (Remote)"

    def __init__(self, job_id):
        self.job_id = job_id

    def get_attribute(self, name):
        return f"job-card-component-ref-{self.job_id}" if name == "componentkey" else None


class _StaleDriver:
    """The card click does not switch the pane: the URL keeps showing another job."""

    def __init__(self, shown):
        self.current_url = f"https://www.linkedin.com/jobs/search-results/?currentJobId={shown}&keywords=x"
        self.scripts = []

    def execute_script(self, script, *args):
        self.scripts.append(script)

    def find_element(self, by, sel):
        return _Btn()

    def find_elements(self, by, sel):
        return [_Btn()]


def _arm(bot, monkeypatch):
    import core
    monkeypatch.setattr(core, "load_profile", lambda: OWNER)
    monkeypatch.setenv("JOBHUB_DRY_RUN", "0")
    monkeypatch.setattr(bot, "handle_easy_apply_modal", lambda d, t: pytest.fail("must not open Easy Apply"))
    monkeypatch.setattr(bot, "PANE_WAIT_SEC", 0.01, raising=False)


def test_linkedin_bot_does_not_apply_when_pane_shows_another_job(li_bot, monkeypatch):
    _arm(li_bot, monkeypatch)
    d = _StaleDriver(shown="4000000002")
    assert li_bot.apply_to_job(d, _Card("4000000001"), set()) is False
    assert not any(s == "arguments[0].click();" for s in d.scripts)


def test_linkedin_bot_does_not_apply_to_a_card_without_id(li_bot, monkeypatch):
    _arm(li_bot, monkeypatch)
    d = _StaleDriver(shown="4000000002")
    assert li_bot.apply_to_job(d, _Card(""), set()) is False
    assert not any(s == "arguments[0].click();" for s in d.scripts)


def test_pane_check_accepts_matching_job(li_bot, monkeypatch):
    monkeypatch.setattr(li_bot, "PANE_WAIT_SEC", 0.01, raising=False)
    assert li_bot.pane_shows(_StaleDriver(shown="4000000001"), "4000000001") is True
    assert li_bot.pane_shows(_StaleDriver(shown="4000000002"), "4000000001") is False


# ---------------------------------------------------------------- the search URL pins India (geoId)
def test_search_url_pins_india_geo_id(li_bot):
    class D:
        url = ""

        def get(self, url):
            D.url = url
    li_bot.config.SEARCH.setdefault("experience_level", [])
    li_bot.search_jobs(D(), "DevOps Engineer")
    assert "geoId=102713980" in D.url and "location=India" in D.url
