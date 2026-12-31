"""B48 owner location rule: remote jobs are open from any country; on-site / hybrid jobs must be in a preferred
city or country (state-only locations count for a preferred city in that state). No hard-coded India."""
from __future__ import annotations

import pytest

import autopilot
from test_b46_sends import OWNER, li_bot  # noqa: F401 - pytest fixture


def P(*locs, country="India"):
    return {"applicant": {"location": {"country": country, "city": "Pune"}}, "search": {"locations": list(locs)}}


# ---------------------------------------------------------------- 1. remote from any country
@pytest.mark.parametrize("location,mode", [
    ("Argentina - Remote", ""), ("Mexico - Remote", ""), ("US Only - Remote", ""), ("Remote - Europe", ""),
    ("Remote (UK)", ""), ("EMEA - Remote", ""), ("Toronto, ON, Canada (Remote)", ""), ("Mexico", "remote"),
    ("Remote, TX", ""), ("Work From Home - Mexico", ""),
])
def test_remote_job_from_any_country_is_eligible(location, mode):
    assert autopilot.location_mismatch(OWNER, {"location": location, "work_mode": mode}) == ""


def test_remote_job_is_eligible_whatever_cities_the_profile_lists():
    assert autopilot.location_mismatch(P("Pune"), {"location": "Buenos Aires, Argentina", "work_mode": "remote"}) == ""
    assert autopilot.location_mismatch(P("Berlin", country="Germany"), {"location": "Canada - Remote"}) == ""


@pytest.mark.parametrize("location,mode", [
    ("London, UK (Hybrid)", ""), ("Toronto, ON, Canada", "onsite"), ("Mexico City, Mexico", "hybrid"),
    ("London, UK - Not Remote", ""),
])
def test_foreign_onsite_or_hybrid_still_needs_a_preferred_place(location, mode):
    assert autopilot.location_mismatch(OWNER, {"location": location, "work_mode": mode}) \
        == "location outside search preferences"


# ---------------------------------------------------------------- 3. state-only locations
@pytest.mark.parametrize("location", ["KA, India", "TS, India", "MH, India", "Karnataka, India", "Telangana"])
def test_state_only_location_matches_a_preferred_city_in_that_state(location):
    assert autopilot.location_mismatch(OWNER, {"location": location}) == ""


@pytest.mark.parametrize("profile,location", [
    (OWNER, "TN, India"),                 # Chennai's state, no preferred city there
    (P("Pune"), "KA, India"),             # Bangalore not preferred
    (OWNER, "Mysuru, KA, India"),         # another city in the state
    (OWNER, "KA, USA"),                   # not the Indian state code
])
def test_state_only_location_without_a_preferred_city_there_is_skipped(profile, location):
    assert autopilot.location_mismatch(profile, {"location": location}) == "location outside search preferences"


# ---------------------------------------------------------------- 4. jobs the removed rule skipped come back once
def _job(db, n, status, reason, score):
    return db.execute("INSERT INTO jobs(source,url,title,company,location,status,score,matched,reason,found_at) VALUES"
                      "('linkedin',?,'DevOps Engineer','Acme','Canada - Remote',?,?,'[]',?,'2026-12-25T00:00:00')",
                      (f"https://www.linkedin.com/jobs/view/{n}", status, score, reason)).lastrowid


def test_removed_rule_skips_come_back_and_owner_skips_stay():
    import core
    with core.db() as db:
        was_ready = _job(db, 801, "skip", "Only for people in Canada", 95)
        at_scoring = _job(db, 802, "skip", "Not open to people in India", 0)
        owner = _job(db, 803, "skip", "skipped by owner", 90)
        other = _job(db, 804, "skip", "title filter", 0)
    assert autopilot.restore_remote_country_skips() == 2
    with core.db() as db:
        rows = {r["id"]: dict(r) for r in db.execute("SELECT id,status,reason FROM jobs")}
    assert rows[was_ready]["status"] == "new" and not rows[was_ready]["reason"]  # re-checked by score_new
    assert rows[at_scoring]["status"] == "new" and not rows[at_scoring]["reason"]  # scored again by score_new
    assert rows[owner] == {"id": owner, "status": "skip", "reason": "skipped by owner"}
    assert rows[other]["status"] == "skip" and rows[other]["reason"] == "title filter"
    assert autopilot.restore_remote_country_skips() == 0  # once


def test_restored_scored_skips_are_rechecked_for_location(monkeypatch):
    import core
    with core.db() as db:
        london = _job(db, 811, "skip", "Only for people in United Kingdom", 95)
        db.execute("UPDATE jobs SET location='Hybrid remote in London, UK' WHERE id=?", (london,))
        argentina = _job(db, 812, "skip", "Not open to people in India", 92)
        db.execute("UPDATE jobs SET location='Argentina - Remote', company='Particle41' WHERE id=?", (argentina,))
        owner = _job(db, 813, "skip", "skipped by owner", 90)
    skills = ["aws", "kubernetes", "docker"]
    monkeypatch.setattr(autopilot.composer, "resume_profile", lambda p: {"skills": skills})
    monkeypatch.setattr(autopilot.composer, "parse_jd", lambda *a, **k: {"min_years": None, "skills": skills})
    prof = {**OWNER, "search": {**OWNER["search"], "title_include": "devops", "title_exclude": "^$",
                                "keywords": ["DevOps"]}}
    autopilot.score_new(prof, {"min_score": 50, "company_blocklist": [], "max_years_tolerance": 1})
    with core.db() as db:
        rows = {r["id"]: dict(r) for r in db.execute("SELECT id,status,reason FROM jobs")}
    assert rows[london]["status"] == "skip" and rows[london]["reason"] == "location outside search preferences"
    assert rows[argentina]["status"] == "scored"
    assert rows[owner] == {"id": owner, "status": "skip", "reason": "skipped by owner"}


def test_score_new_no_longer_skips_ready_foreign_remote_jobs(monkeypatch):
    import core
    with core.db() as db:
        jid = _job(db, 805, "scored", "", 97)
    monkeypatch.setattr(autopilot.composer, "resume_profile", lambda p: {"skills": []})
    autopilot.score_new(OWNER, {"min_score": 50, "company_blocklist": [], "max_years_tolerance": 1})
    with core.db() as db:
        assert db.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()["status"] == "scored"


# ---------------------------------------------------------------- 2. preferred country, not hard-coded India
@pytest.mark.parametrize("locs,country,expected", [
    (["Pune", "Remote"], "India", "India"),
    (["Berlin, Germany", "Remote"], "India", "Germany"),
    (["London", "Remote"], "India", "United Kingdom"),
    (["Remote", "Canada"], "India", "Canada"),
    (["Remote"], "United States", "United States"),
])
def test_preferred_country_comes_from_the_profile(locs, country, expected):
    assert autopilot.preferred_country(P(*locs, country=country)).lower() == expected.lower()


def test_bulk_bot_config_searches_the_preferred_country(monkeypatch, tmp_path):
    import core
    import server_apply
    prof = core.load_profile()
    prof["search"]["locations"] = ["Berlin, Germany", "Remote"]
    monkeypatch.setattr(core, "load_profile", lambda: prof)
    monkeypatch.setattr(core, "TOOLS", tmp_path)
    (tmp_path / "multi-platform-job-apply-bot").mkdir()
    server_apply.prepare_linkedin({})
    cfg = (tmp_path / "multi-platform-job-apply-bot" / "config.py").read_text(encoding="utf-8")
    assert "\"location\": 'Germany'" in cfg


# ---------------------------------------------------------------- LinkedIn bulk bot
@pytest.mark.parametrize("location", ["Cyprus (Remote)", "Buenos Aires, Argentina (Remote)", "United States (Remote)"])
def test_linkedin_card_for_remote_job_abroad_is_applied(li_bot, monkeypatch, location):
    import core
    monkeypatch.setattr(core, "load_profile", lambda: OWNER)
    assert li_bot.location_skip(location) == ""


@pytest.mark.parametrize("location", ["KA, India", "TS, India", "MH, India"])
def test_linkedin_card_state_only_location_is_applied(li_bot, monkeypatch, location):
    import core
    monkeypatch.setattr(core, "load_profile", lambda: OWNER)
    assert li_bot.location_skip(location) == ""


@pytest.mark.parametrize("location", ["Utrecht, Netherlands (Hybrid)", "London, UK", ""])
def test_linkedin_card_foreign_office_job_is_skipped(li_bot, monkeypatch, location):
    import core
    monkeypatch.setattr(core, "load_profile", lambda: OWNER)
    assert li_bot.location_skip(location)


class _D:
    url = ""

    def get(self, url):
        _D.url = url


@pytest.mark.parametrize("country,geo", [("India", "102713980"), ("United States", "103644278"),
                                         ("Germany", "101282230"), ("Canada", "101174742")])
def test_linkedin_geo_id_follows_the_preferred_country(li_bot, monkeypatch, country, geo):
    monkeypatch.setitem(li_bot.config.SEARCH, "location", country)
    li_bot.config.SEARCH.setdefault("experience_level", [])
    li_bot.search_jobs(_D(), "DevOps Engineer")
    assert f"geoId={geo}" in _D.url
    assert sum(g in _D.url for g in ("102713980", "103644278", "101282230", "101174742")) == 1


def test_linkedin_worldwide_remote_search(li_bot, monkeypatch):
    monkeypatch.setitem(li_bot.config.SEARCH, "location", "India")
    li_bot.config.SEARCH.setdefault("experience_level", [])
    li_bot.search_jobs(_D(), "DevOps Engineer", remote_worldwide=True)
    assert "f_WT=2" in _D.url and "geoId=92000000" in _D.url and "102713980" not in _D.url
    assert "f_AL=true" in _D.url


def test_linkedin_bot_runs_local_and_worldwide_remote_search_per_keyword(li_bot, monkeypatch):
    monkeypatch.setitem(li_bot.config.SEARCH, "keywords", ["DevOps", "SRE"])
    assert li_bot.search_plan() == [("DevOps", False), ("SRE", False), ("DevOps", True), ("SRE", True)]


# ---------------------------------------------------------------- 6. work authorization only from the profile
def _legal_answer(li_bot, monkeypatch, question, personal, auth):
    """The bot has no rule of its own any more: find_answer asks the shared decision with the values of its config."""
    monkeypatch.setattr(li_bot.config, "PERSONAL", personal)
    monkeypatch.setattr(li_bot.config, "WORK_AUTH", auth)
    return li_bot.find_answer(question, location="India")


def test_foreign_job_work_authorization_is_never_invented(li_bot, monkeypatch):
    personal = {"city": "Pune", "country": "India"}
    empty = {"authorized_to_work": "", "require_sponsorship": ""}
    assert _legal_answer(li_bot, monkeypatch, "Are you legally authorized to work in Argentina?", personal, empty) == ""
    assert _legal_answer(li_bot, monkeypatch, "Will you require visa sponsorship to work in Canada?", personal, empty) == ""
    india_only = {"authorized_to_work": {"India": "Yes"}, "require_sponsorship": ""}
    assert _legal_answer(li_bot, monkeypatch, "Are you legally authorized to work in Argentina?", personal, india_only) != "Yes"
    assert _legal_answer(li_bot, monkeypatch, "Will you require visa sponsorship to work in Canada?", personal, india_only) == ""


def test_foreign_job_work_authorization_uses_the_profile_value_when_given(li_bot, monkeypatch):
    personal = {"city": "Pune", "country": "India"}
    auth = {"authorized_to_work": {"India": "Yes", "Canada": "Yes", "Mexico": "No"}, "require_sponsorship": ""}
    assert _legal_answer(li_bot, monkeypatch, "Are you legally authorized to work in Canada?", personal, auth) == "Yes"
    assert _legal_answer(li_bot, monkeypatch, "Are you legally authorized to work in Mexico?", personal, auth) == "No"