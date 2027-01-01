"""The link host and the employers' pages of the found-jobs tests. Nothing here reaches the network."""
import threading
from types import SimpleNamespace

import pytest

import autopilot
import career_discovery as cd
import career_page_finder
import career_resolve


@pytest.fixture
def lookups(monkeypatch):
    """answers: link -> address, (status, headers) or an exception. pages: address -> what the page says about its employer."""
    kit = SimpleNamespace(answers={}, pages={}, asked=[], opened=[], lock=threading.Lock())
    kit.profile = {"search": {"keywords": ["Site Reliability Engineer"], "locations": [], "title_include": ".", "title_exclude": ""}}
    kit.config = autopilot.cfg(kit.profile)

    def head(url, **kw):
        assert url.startswith("https://freehire.me/") and kw["allow_redirects"] is False and kw["timeout"] <= 5
        with kit.lock:
            kit.asked.append(url)
        got = kit.answers.get(url, (404, {}))
        if isinstance(got, Exception):
            raise got
        if isinstance(got, str):
            got = (302, {"Location": got})
        return SimpleNamespace(status_code=got[0], headers=got[1])

    def read(job, url):
        with kit.lock:
            kit.opened.append(url)
        return {"says": "nothing", "name": "", "url": url, **kit.pages.get(url, {})}

    monkeypatch.setattr(cd.requests, "head", head)
    monkeypatch.setattr(career_resolve, "read_employer", read)
    monkeypatch.setattr(career_page_finder, "validate_public_url",
                        lambda url: ("93.184.216.34", "") if not career_page_finder._url_refusal(url)[2] else (None, "refused"))
    monkeypatch.setattr(cd, "LOOKUP_GAP", 0)
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    monkeypatch.setattr(autopilot, "score_job", lambda p, c, rp, job: (70.0, ["a", "b"], ""))
    monkeypatch.setattr(autopilot, "_safe_resume_profile", lambda p: {"text": "", "skills": set(), "bullets": []})
    return kit
