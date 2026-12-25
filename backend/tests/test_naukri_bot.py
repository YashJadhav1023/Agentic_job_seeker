"""Naukri bot helpers (vendored job-automation + our hubguard patch)."""
import asyncio
import importlib.util
from pathlib import Path


GUARD = Path(__file__).resolve().parent.parent / "vendor-patches" / "job-automation-hubguard.py"


def _guard(monkeypatch, headless="0"):
    monkeypatch.setenv("JOBHUB_HEADLESS", headless)
    monkeypatch.setenv("JOBHUB_HUB_DIR", str(Path(__file__).resolve().parent.parent / "hub"))
    spec = importlib.util.spec_from_file_location("hubguard_t", GUARD)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_human_check_text(monkeypatch):
    g = _guard(monkeypatch)
    assert g.human_check("To continue your request please check the box to let us know you’re human")
    assert g.human_check("Access Denied\nYou don't have permission")
    assert not g.human_check("DevOps Engineer\nApply\n3-5 years\nThe applicant has access denied lists")


def test_naukri_403_in_board_scanner_stops_immediately_and_keeps_the_posting(monkeypatch):
    from types import SimpleNamespace
    import attention
    import core
    import pytest
    import review_inbox
    g = _guard(monkeypatch)
    monkeypatch.setattr(g, "DRY_RUN", False)
    monkeypatch.setattr(core, "load_profile", lambda: {"search": {"title_include": "DevOps", "title_exclude": "Senior"}})
    monkeypatch.setattr(attention, "request", lambda *a: pytest.fail("403 is not a user-solvable challenge"))
    paused = []
    monkeypatch.setattr(attention, "pause_platform", lambda platform, reason: paused.append(platform))
    calls = []
    url = "https://www.naukri.com/job-listings-devops-engineer-acme-123"

    async def goto(target, **kwargs):
        calls.append(target)
        return SimpleNamespace(status=403)

    with pytest.raises(SystemExit):
        asyncio.run(g.safe_goto(SimpleNamespace(goto=goto), url, naukri_card={
            "title": "DevOps Engineer", "url": url, "company": "Acme", "location": "Pune"}))
    assert calls == [url] and paused == ["naukri"]
    [item] = review_inbox.items()
    assert item["handoff_url"] == url


def test_naukri_board_scanner_403_in_preview_does_not_pause_or_touch_other_sites(monkeypatch):
    from types import SimpleNamespace
    import attention
    import pytest
    g = _guard(monkeypatch)
    monkeypatch.setattr(g, "DRY_RUN", True)
    monkeypatch.setattr(attention, "pause_platform", lambda *args: pytest.fail("preview cannot block live runs"))

    async def goto(*args, **kwargs):
        return SimpleNamespace(status=403)

    page = SimpleNamespace(goto=goto)
    with pytest.raises(SystemExit):
        asyncio.run(g.safe_goto(page, "https://www.naukri.com/mnjuser/homepage"))
    assert asyncio.run(g.safe_goto(page, "https://example.com/")).status == 403


def test_unique_cards_keeps_order_drops_dupes_and_empty(monkeypatch):
    g = _guard(monkeypatch)
    rows = [{"title": "DevOps Engineer", "url": "https://www.naukri.com/job-listings-a-1?src=x", "company": "A "},
            {"title": "DevOps Engineer", "url": "https://www.naukri.com/job-listings-a-1?src=y"},
            {"title": "", "url": "https://www.naukri.com/job-listings-b-2"},
            {"title": "SRE", "url": ""},
            {"title": "Cloud Engineer", "url": "https://www.naukri.com/job-listings-c-3", "location": "Pune"}]
    out = g.unique_cards(rows)
    assert [c["title"] for c in out] == ["DevOps Engineer", "Cloud Engineer"]
    assert out[0]["company"] == "A" and out[1]["location"] == "Pune"


class _Page:
    url = "https://www.naukri.com/job-listings-x"


def test_wait_for_human_asks_and_continues(monkeypatch):
    import attention
    g = _guard(monkeypatch)
    monkeypatch.setenv("DISPLAY", ":99")
    monkeypatch.setattr(attention, "available", lambda profile=None: True)
    asked = []
    monkeypatch.setattr(attention, "request", lambda *a, **k: asked.append(a) or 7)
    states = iter([{"status": "open", "expires": 9e12}] * 3)
    monkeypatch.setattr(attention, "get", lambda rid: next(states))
    done = []
    monkeypatch.setattr(attention, "resolve", lambda rid, st="done": done.append((rid, st)) or True)
    seen = iter([False, True])

    async def clear():
        return next(seen)
    ok = asyncio.run(g.wait_for_human(_Page(), "Naukri", "human_check", "check box", clear, poll=0))
    assert ok and asked[0][0] == "human_check" and done == [(7, "done")]


def test_wait_for_human_off_when_headless(monkeypatch):
    g = _guard(monkeypatch, headless="1")

    async def clear():
        return True
    assert asyncio.run(g.wait_for_human(_Page(), "Naukri", "login", "x", clear, poll=0)) is False


def test_wait_for_human_gives_up_when_skipped(monkeypatch):
    import attention
    import pytest
    monkeypatch.setenv("JOBHUB_DRY_RUN", "0")
    g = _guard(monkeypatch)
    monkeypatch.setattr(g, "DRY_RUN", False)
    monkeypatch.setattr(attention, "available", lambda profile=None: True)
    monkeypatch.setattr(attention, "request", lambda *a, **k: 3)
    monkeypatch.setattr(attention, "get", lambda rid: {"status": "skipped", "expires": 9e12})
    paused = []
    monkeypatch.setattr(attention, "pause_platform", lambda site, reason: paused.append((site, reason)) or True)

    async def clear():
        return False
    with pytest.raises(SystemExit) as exc:
        asyncio.run(g.wait_for_human(_Page(), "Naukri", "login", "x", clear, poll=0))
    assert exc.value.code == 3
    assert paused == [("naukri", "Naukri login not answered")]


def test_dry_run_unanswered_check_stops_without_claiming_a_pause(monkeypatch, capsys):
    import attention
    import pytest
    g = _guard(monkeypatch)
    monkeypatch.setattr(g, "DRY_RUN", True)
    monkeypatch.setattr(attention, "available", lambda profile=None: True)
    monkeypatch.setattr(attention, "request", lambda *a, **k: 3)
    monkeypatch.setattr(attention, "get", lambda rid: {"status": "skipped", "expires": 9e12})
    paused = []
    monkeypatch.setattr(attention, "pause_platform", lambda site, reason: paused.append(site) or True)

    async def clear():
        return False
    with pytest.raises(SystemExit):
        asyncio.run(g.wait_for_human(_Page(), "Naukri", "login", "x", clear, poll=0))
    assert paused == [] and "paused on cooldown" not in capsys.readouterr().out


def test_failed_pause_is_not_reported_as_paused(monkeypatch, capsys):
    import attention
    import pytest
    g = _guard(monkeypatch)
    monkeypatch.setattr(g, "DRY_RUN", False)
    monkeypatch.setattr(attention, "available", lambda profile=None: True)
    monkeypatch.setattr(attention, "request", lambda *a, **k: 3)
    monkeypatch.setattr(attention, "get", lambda rid: {"status": "skipped", "expires": 9e12})
    monkeypatch.setattr(attention, "pause_platform", lambda site, reason: False)

    async def clear():
        return False
    with pytest.raises(SystemExit):
        asyncio.run(g.wait_for_human(_Page(), "Naukri", "login", "x", clear, poll=0))
    assert "paused on cooldown" not in capsys.readouterr().out


def test_apply_jobs_respects_cooldown_unless_ignored(monkeypatch):
    import core
    import server
    import autopilot
    import browser_runtime
    monkeypatch.setattr(browser_runtime, "installed_executable", lambda: "fixture-chrome")
    p = core.load_profile()
    p["safety"] = {"dry_run_default": True, "confirmed_by_user": False}
    monkeypatch.setattr(core, "load_profile", lambda: p)
    monkeypatch.setattr(server, "_has_session", lambda pl: True)
    monkeypatch.setattr(autopilot, "platform_blocked", lambda pl: "rate limited" if pl == "naukri" else "")

    # Blocked without ignore_cooldown
    r = server.apply_jobs({"platform": "naukri"})
    assert "error" in r and "cooldown" in r["error"]

    # Overridden with ignore_cooldown=True
    monkeypatch.setattr(server, "_write_job_automation_config", lambda p, limit: None)
    monkeypatch.setattr(core, "spawn", lambda *a, **k: {"run_id": "r_ok"})
    r_ok = server.apply_jobs({"platform": "naukri", "ignore_cooldown": True})
    assert r_ok.get("run_id") == "r_ok"


def test_apply_jobs_naukri_runs_headed_and_points_at_hub(monkeypatch, tmp_path):
    import core
    import server
    import browser_runtime
    monkeypatch.setattr(browser_runtime, "installed_executable", lambda: "fixture-chrome")
    p = core.load_profile()
    p["safety"] = {"dry_run_default": True, "confirmed_by_user": False}
    p["browser"] = {"headless": True}
    monkeypatch.setattr(core, "load_profile", lambda: p)
    monkeypatch.setattr(server, "_has_session", lambda pl: True)
    monkeypatch.setattr(server, "_write_job_automation_config", lambda p, limit: None)
    monkeypatch.setenv("DISPLAY", ":99")
    got = {}
    monkeypatch.setattr(core, "spawn", lambda kind, argv, cwd, env, dry, args: got.update(env=env, kind=kind) or {"run_id": "r"})
    r = server.apply_jobs({"platform": "naukri", "dry_run": True})
    assert got["env"]["JOBHUB_HEADLESS"] == "0" and r["headless"] is False
    assert got["env"]["JOBHUB_HUB_DIR"].endswith("hub")


def test_wait_for_login_asks_user_when_session_expired(monkeypatch):
    g = _guard(monkeypatch)
    calls = []

    async def fake_wait(page, site, kind, reason, is_clear, job="", poll=5.0):
        calls.append((site, kind))
        page.url = "https://www.naukri.com/mnjuser/homepage"
        return await is_clear()
    monkeypatch.setattr(g, "wait_for_human", fake_wait)

    class P:
        url = "https://www.naukri.com/nlogin/login"

        async def goto(self, u, wait_until=None, timeout=None):
            pass

        async def wait_for_timeout(self, ms):
            pass
    asyncio.run(g.wait_for_login(P(), "https://www.naukri.com/mnjuser/homepage", lambda u: "mnjuser" in u))
    assert calls == [("Naukri", "login")]


def test_wait_for_login_gives_first_load_45s_and_retries_once(monkeypatch):
    g = _guard(monkeypatch)
    seen = []

    class P:
        url = "https://www.naukri.com/mnjuser/homepage"

        async def goto(self, u, wait_until=None, timeout=None):
            seen.append(timeout)
            if len(seen) == 1:
                raise g.PlaywrightTimeout("Page.goto: Timeout exceeded")

        async def wait_for_timeout(self, ms):
            pass
    asyncio.run(g.wait_for_login(P(), "https://www.naukri.com/mnjuser/homepage", lambda u: "mnjuser" in u))
    assert seen == [45000, 45000]


def test_wait_for_human_stops_when_done_but_never_clear(monkeypatch):
    import attention
    g = _guard(monkeypatch)
    monkeypatch.setenv("DISPLAY", ":99")
    monkeypatch.setattr(attention, "available", lambda profile=None: True)
    monkeypatch.setattr(attention, "request", lambda *a, **k: 7)
    monkeypatch.setattr(attention, "get", lambda rid: {"status": "done", "expires": 9e12})
    monkeypatch.setattr(attention, "resolve", lambda rid, st="done": False)

    async def never_clear():
        return False

    async def go():
        return await asyncio.wait_for(g.wait_for_human(_Page(), "Naukri", "human_check", "check box", never_clear, poll=0), 2)
    assert asyncio.run(go()) is True


def test_wait_for_login_retries_http2_protocol_error_and_leaves_error_page(monkeypatch):
    import pytest
    g = _guard(monkeypatch)
    seen = []

    class P:
        url = "https://www.naukri.com/mnjuser/homepage"

        async def goto(self, u, wait_until=None, timeout=None):
            seen.append(u)
            if u == "about:blank":
                self.url = "about:blank"
                return
            if len(seen) == 1:
                self.url = "chrome-error://chromewebdata/"
                raise RuntimeError("Page.goto: net::ERR_HTTP2_PROTOCOL_ERROR at https://www.naukri.com/mnjuser/homepage")
            self.url = u

        async def wait_for_timeout(self, ms):
            pass

    asyncio.run(g.wait_for_login(P(), "https://www.naukri.com/mnjuser/homepage", lambda u: "mnjuser" in u))
    assert seen == [
        "https://www.naukri.com/mnjuser/homepage",
        "about:blank",
        "https://www.naukri.com/mnjuser/homepage",
    ]


def test_wait_for_login_http2_error_exhausted_raises_clean_runtime_error(monkeypatch):
    import pytest
    g = _guard(monkeypatch)
    attempts = []

    class P:
        url = "about:blank"

        async def goto(self, u, wait_until=None, timeout=None):
            if u == "about:blank":
                return
            attempts.append(u)
            self.url = "chrome-error://chromewebdata/"
            raise RuntimeError("Page.goto: net::ERR_HTTP2_PROTOCOL_ERROR at https://www.naukri.com/mnjuser/homepage")

        async def wait_for_timeout(self, ms):
            pass

    # B46: an exhausted HTTP/2 failure at the Naukri sign-in is a site block, a clean stop (exit 3).
    with pytest.raises(SystemExit):
        asyncio.run(g.wait_for_login(P(), "https://www.naukri.com/mnjuser/homepage", lambda u: "mnjuser" in u))
    assert len(attempts) == 2


def test_safe_goto_does_not_retry_non_transient_errors(monkeypatch):
    import pytest
    g = _guard(monkeypatch)
    calls = []

    class P:
        url = "about:blank"

        async def goto(self, u, wait_until=None, timeout=None):
            calls.append(u)
            raise RuntimeError("Page.goto: net::ERR_NAME_NOT_RESOLVED at https://naukri.invalid")

        async def wait_for_timeout(self, ms):
            pass

    with pytest.raises(RuntimeError, match="ERR_NAME_NOT_RESOLVED"):
        asyncio.run(g.safe_goto(P(), "https://naukri.invalid"))
    assert calls == ["https://naukri.invalid"]


def test_naukri_patch_uses_safe_goto_for_navigations():
    naukri_file = Path(__file__).resolve().parent.parent / "tools" / "job-automation" / "platforms" / "naukri.py"
    if naukri_file.exists():
        text = naukri_file.read_text(encoding="utf-8")
        assert "safe_goto" in text and "page.goto(" not in text
    patch_text = (Path(__file__).resolve().parent.parent / "vendor-patches" / "job-automation.patch").read_text(encoding="utf-8")
    assert "safe_goto" in patch_text

