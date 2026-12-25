"""B46: genuine employer ATS links advertised by LinkedIn reach the career runner; other links stay refused."""
from __future__ import annotations

import pytest

import career_resolve
import selected_apply
from test_career_resolve import R, board_job
from test_selected_apply import candidate  # noqa: F401 - pytest fixture
from test_vault_keka_sort_ui import _route

WIPRO = "https://wipro-limited.contactrh.com/jobs/12/44644836/en_US"
RIPPLING = ("https://ats.rippling.com/netwrix-corporation/jobs/5d128e4b-ec00-4962-bfd6-bf3e1abd1a55"
            "?jobSite=LinkedIn&src=LinkedIn")
SOPRA = "https://jobs.smartrecruiters.com/SopraSteria1/744000166950466-specialiste-devops-junior"


# ---------------------------------------------------------------- hosted ATS links that were refused live
@pytest.mark.parametrize("link,company", [
    (WIPRO, "Wipro"),
    (RIPPLING, "Netwrix Corporation"),
    (SOPRA, "Sopra Steria"),
    ("https://jobs.smartrecruiters.com/TheWarehouseGroup1/744000168630325-devops-engineers", "The Warehouse Group"),
])
def test_owned_hosted_ats_posting_enters_career_runner(candidate, link, company):
    entered, state, _result, row = _route(candidate, link, company)
    assert entered == [link]
    assert state == "applied"
    assert "hosted ATS posting" in row["resolve_note"]


@pytest.mark.parametrize("link,company", [
    (WIPRO, "Infosys"),                                              # another company's tenant
    ("https://ats.rippling.com/pythian/jobs/b5eb1e6a", "Netwrix Corporation"),
    ("https://ats.rippling.com/netwrix-corporation/jobs", "Netwrix Corporation"),  # board index, no posting
    ("https://wipro-limited.contactrh.com/", "Wipro"),               # portal home, no posting
    ("https://wipro-limited.contactrh.com.evil.example/jobs/12/1", "Wipro"),       # look-alike host
    ("https://jobs.smartrecruiters.com/SopraSteria1/744000166950466", "Sopra"),     # partial-name company
    ("https://jobs.vodafone.com/careers/job/563018698204824?domain=vodafone.com", "VOIS"),  # other company's site
    ("https://jobs.echostar.com/jobs/98232", "DISH Network Technologies"),
])
def test_other_company_or_index_link_stays_refused(candidate, link, company):
    entered, state, result, row = _route(candidate, link, company)
    assert entered == []
    assert state == "needs_review"
    assert not row["apply_url"]
    assert "was not verified or route is not eligible" not in result["fallback_reason"]


def test_not_public_ats_reason_is_readable():
    assert "not_public_ats" in selected_apply._VERIFY_DETAIL_MESSAGES


# ---------------------------------------------------------------- grnh.se Greenhouse short links
def _gh_http(location, body):
    calls = []

    def get(url, **kwargs):
        calls.append(url)
        assert kwargs.get("allow_redirects") is False
        if url.startswith("https://grnh.se/"):
            return R({}, 301) if location is None else _Redirect(location)
        if url.startswith("https://boards-api.greenhouse.io/"):
            return R(body)
        return R({}, 404)
    get.calls = calls
    return get


class _Redirect(R):
    def __init__(self, location):
        super().__init__({}, 301)
        self.headers = {"Location": location}


def test_greenhouse_short_link_resolves_to_the_verified_board_posting():
    job = board_job(company="LogicMonitor", title="DevOps Engineer", location="Pune")
    http = _gh_http("https://boards.greenhouse.io/logicmonitor/jobs/42?gh_src=x",
                    {"id": 42, "title": "DevOps Engineer", "location": {"name": "Pune"}})
    target = career_resolve.verify_explicit_route(job, "https://grnh.se/u0fgeex21us", http=http)
    assert target == "https://boards.greenhouse.io/logicmonitor/jobs/42?gh_src=x"


@pytest.mark.parametrize("location", [
    "https://boards.greenhouse.io/othercorp/jobs/42",       # another company's board
    "https://evil.example/logicmonitor/jobs/42",           # not Greenhouse
    "https://grnh.se/again",                               # no second hop
    None,                                                  # no Location header
])
def test_greenhouse_short_link_to_anything_else_is_refused(location):
    job = board_job(company="LogicMonitor", title="DevOps Engineer", location="Pune")
    http = _gh_http(location, {"id": 42, "title": "DevOps Engineer", "location": {"name": "Pune"}})
    detail = {}
    assert career_resolve.verify_explicit_route(job, "https://grnh.se/u0fgeex21us", http=http, detail=detail) == ""
    assert detail["why"] != "ok"


# ---------------------------------------------------------------- Naukri login blocked with ERR_HTTP2_PROTOCOL_ERROR
def _http2_page(attempts):
    class P:
        url = "about:blank"

        async def goto(self, u, wait_until=None, timeout=None):
            if u == "about:blank":
                return
            attempts.append(u)
            self.url = "chrome-error://chromewebdata/"
            raise RuntimeError(f"Page.goto: net::ERR_HTTP2_PROTOCOL_ERROR at {u}")

        async def wait_for_timeout(self, ms):
            pass
    return P()


def test_naukri_login_http2_block_stops_cleanly_and_pauses_naukri(monkeypatch, capsys):
    import asyncio
    import attention
    import naukri_routes
    from test_naukri_bot import _guard
    g = _guard(monkeypatch)
    monkeypatch.setattr(g, "DRY_RUN", False)
    paused, attempts = [], []
    monkeypatch.setattr(attention, "pause_platform", lambda platform, reason: paused.append((platform, reason)) or True)
    monkeypatch.setattr(attention, "request", lambda *a: pytest.fail("a site block is not a user-solvable check"))
    with pytest.raises(SystemExit) as stop:
        asyncio.run(g.wait_for_login(_http2_page(attempts), "https://www.naukri.com/mnjuser/homepage",
                                     lambda u: "mnjuser" in u))
    assert stop.value.code == 3
    assert len(attempts) == 2                      # the existing single retry, nothing more
    assert paused == [("naukri", naukri_routes.LOGIN_BLOCKED)]
    assert naukri_routes.LOGIN_BLOCKED in capsys.readouterr().out
    assert naukri_routes.denial_pause(naukri_routes.LOGIN_BLOCKED)


def test_naukri_login_http2_block_in_preview_does_not_pause(monkeypatch):
    import asyncio
    import attention
    from test_naukri_bot import _guard
    g = _guard(monkeypatch)
    monkeypatch.setattr(g, "DRY_RUN", True)
    monkeypatch.setattr(attention, "pause_platform", lambda *a: pytest.fail("preview cannot pause live runs"))
    with pytest.raises(SystemExit):
        asyncio.run(g.wait_for_login(_http2_page([]), "https://www.naukri.com/mnjuser/homepage",
                                     lambda u: "mnjuser" in u))


def test_other_site_login_http2_error_still_raises(monkeypatch):
    import asyncio
    import attention
    from test_naukri_bot import _guard
    g = _guard(monkeypatch)
    monkeypatch.setattr(g, "DRY_RUN", False)
    monkeypatch.setattr(attention, "pause_platform", lambda *a: pytest.fail("only Naukri is paused here"))
    with pytest.raises(RuntimeError, match="ERR_HTTP2_PROTOCOL_ERROR"):
        asyncio.run(g.wait_for_login(_http2_page([]), "https://www.linkedin.com/feed/", lambda u: "feed" in u))


# ---------------------------------------------------------------- remote jobs limited to another country (Particle41)
OWNER = {"applicant": {"location": {"country": "India", "city": "Pune"}},
         "search": {"locations": ["Pune", "Bangalore", "Hyderabad", "Remote"]}}


@pytest.mark.parametrize("location,reason", [
    ("Argentina - Remote", "Only for people in Argentina"),
    ("Mexico - Remote", "Only for people in Mexico"),
    ("US Only - Remote", "Not open to people in India"),
])
def test_remote_job_for_another_country_does_not_match_even_with_remote_chosen(location, reason):
    import autopilot
    assert autopilot.location_mismatch(OWNER, {"location": location}) == reason


@pytest.mark.parametrize("location", ["India - Remote", "Remote", "Worldwide - Remote", "Remote - Anywhere",
                                      "India - Hybrid; Pune, Maharashtra, India"])
def test_india_and_worldwide_remote_still_match(location):
    import autopilot
    assert autopilot.location_mismatch(OWNER, {"location": location}) == ""


def test_scored_foreign_remote_job_is_kept_but_no_longer_ready():
    import autopilot
    import core
    with core.db() as db:
        bad = db.execute("INSERT INTO jobs(source,url,title,company,location,status,score,matched,found_at) VALUES"
                         "('linkedin','https://www.linkedin.com/jobs/view/543','DevOps Engineer','Particle41',"
                         "'Argentina - Remote','scored',100,'[]','2026-12-25T00:00:00')").lastrowid
        ok = db.execute("INSERT INTO jobs(source,url,title,company,location,status,score,matched,found_at) VALUES"
                        "('linkedin','https://www.linkedin.com/jobs/view/544','DevOps Engineer','Particle41',"
                        "'India - Remote','scored',97,'[]','2026-12-25T00:00:00')").lastrowid
    autopilot.skip_foreign_remote(OWNER)
    with core.db() as db:
        rows = {r["id"]: dict(r) for r in db.execute("SELECT id,status,reason FROM jobs")}
    assert rows[bad]["status"] == "skip" and rows[bad]["reason"] == "Only for people in Argentina"
    assert rows[ok]["status"] == "scored"


# ---------------------------------------------------------------- LinkedIn bulk bot on the new /jobs/search-results/ page
NEW_LAYOUT = """<html><body><main>
<div componentkey="job-card-component-ref-4494407780" role="button"><div componentkey="job-card-component-ref-4494407780">
<p>Platform Engineer</p><p>Propel</p><p>Pune, Maharashtra, India (Remote)</p></div></div>
<div componentkey="job-card-component-ref-4494407781" role="button"><div componentkey="job-card-component-ref-4494407781">
<p>DevOps Engineer</p><p>Arival Bank</p><p>Cyprus (Remote)</p></div></div>
<div componentkey="job-card-component-ref-4494407782" role="button"><div componentkey="job-card-component-ref-4494407782">
<p>Site Reliability Engineer</p><p>Axual</p><p>Utrecht, Netherlands (Hybrid)</p></div></div>
</main></body></html>"""


class _El:
    def __init__(self, node):
        self.node = node

    @property
    def text(self):
        return "\n".join(t.strip() for t in self.node.itertext() if t.strip())


class _PageDriver:
    def __init__(self, html):
        import lxml.html
        self.tree = lxml.html.fromstring(html)

    def find_elements(self, by, sel):
        if by != "xpath":
            return []
        return [_El(n) for n in self.tree.xpath(sel)]


@pytest.fixture
def li_bot(monkeypatch, tmp_path):
    from test_r9b_legacy3 import _load_bot
    return _load_bot(monkeypatch)


def test_linkedin_bot_finds_one_card_per_job_on_the_new_search_page(li_bot):
    cards = li_bot.get_job_cards(_PageDriver(NEW_LAYOUT))
    assert len(cards) == 3


def test_linkedin_card_facts_and_location_guard(li_bot, monkeypatch):
    import core
    monkeypatch.setattr(core, "load_profile", lambda: OWNER)
    cards = li_bot.find_job_cards(_PageDriver(NEW_LAYOUT))
    facts = [li_bot.card_facts(c) for c in cards]
    assert facts[0] == ("Platform Engineer", "Propel", "Pune, Maharashtra, India (Remote)")
    assert li_bot.location_skip(facts[0][2]) == ""
    assert li_bot.location_skip(facts[1][2])          # Cyprus remote: not for India
    assert li_bot.location_skip(facts[2][2])          # Netherlands hybrid
    assert li_bot.location_skip("")                   # unknown location: never applied blind
