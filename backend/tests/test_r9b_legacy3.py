"""Round 9b fix round 3, legacy bulk bots (Codex pass-3 findings N3, N5, N6, N7, N8 and the legacy half of N16).
Synthetic data, fake drivers and fake processes only; no browser, no job site."""
import importlib.util
import json
import sys
import types
from pathlib import Path

import pytest

import autopilot
import browser_runtime
import career_apply
import core
import server

BOT_DIR = Path(__file__).resolve().parents[1] / "tools" / "multi-platform-job-apply-bot"


@pytest.fixture(autouse=True)
def _stop_file(tmp_path, monkeypatch):
    monkeypatch.setattr(autopilot, "STOP_FILE", tmp_path / "STOP")


def _profile(tmp_path, *, cap=3, confirmed=True):
    pdf = tmp_path / "resume.pdf"
    pdf.write_bytes(b"%PDF-1.4\n")
    return {
        "applicant": {"name": "Test Candidate", "email": "candidate@example.invalid", "phone": "0000000000",
                      "location": "Remote", "resume_path": str(pdf)},
        "compensation": {"current_ctc_inr": 0, "notice_period_days": 0},
        "search": {"keywords": ["Software Engineer"], "locations": ["Remote"], "title_include": "engineer",
                   "title_exclude": "intern", "skills": []},
        "limits": {"max_applies_per_day_total": cap, "max_applies_per_run_per_platform": 5,
                   "delay_between_jobs_sec": 1, "delay_between_searches_sec": 1},
        "safety": {"confirmed_by_user": confirmed, "dry_run_default": True},
        "autopilot": {"career_apply_max_per_run": 5, "career_apply_max_per_day": 40},
        "browser": {"headless": True},
    }


def _queue_row(rid, kind, env, dry=0, args=None):
    with core.db() as c:
        c.execute("INSERT INTO run_queue(id,kind,argv,cwd,env,dry_run,args,parent,queued_at) VALUES(?,?,?,?,?,?,?,?,?)",
                  (rid, kind, json.dumps(["py"]), ".", json.dumps(env), dry, json.dumps(args or {}), "", core.now_iso()))


def _add_application(url, status="applied", platform="career"):
    with core.db() as c:
        c.execute("INSERT INTO applications(platform,title,company,location,url,status,at) VALUES(?,?,?,?,?,?,?)",
                  (platform, "Engineer", "Other", "", url, status, core.now_iso()))


def _add_task(job_id, url, *, state, result, run_id="r-x", dry=0):
    now = core.now_iso()
    with core.db() as c:
        return c.execute(
            "INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,previous_status,"
            "created_at,updated_at,result) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (f"b-{job_id}", job_id, run_id, "career", url, dry, state, "scored", now, now, json.dumps(result))).lastrowid


@pytest.fixture
def dispatch_env(tmp_path, monkeypatch):
    """A dispatcher with no running work and a launch stub; the profile is the owner's current one."""
    prof = _profile(tmp_path)
    launched = []
    monkeypatch.setattr(core, "load_profile", lambda: prof)
    monkeypatch.setattr(core, "missing_profile_fields", lambda _p: [])
    monkeypatch.setattr(core, "applied_today", lambda: 0)
    monkeypatch.setattr(core, "_launch",
                        lambda rid, kind, argv, cwd, env, dry, args: launched.append((rid, dict(env))) or {})
    return prof, launched


def _not_started(rid):
    st = core.run_status(rid, 5)
    return st["running"] is False and core.queue_position(rid) == 0 and st["exit_code"] not in (None, 0)


# ---------------------------------------------------------------- N6: a whole-number float cap
def test_n6_apply_jobs_stores_a_whole_number_cap_as_an_integer(tmp_path, monkeypatch):
    prof = _profile(tmp_path, cap=5.0)
    calls = []
    monkeypatch.setattr(autopilot, "platform_blocked", lambda _pl: None)
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(core, "applied_today", lambda: 1)
    monkeypatch.setattr(core, "missing_profile_fields", lambda _p: [])
    monkeypatch.setattr(core, "load_profile", lambda: prof)
    monkeypatch.setattr(server, "_has_session", lambda _pl: True)
    monkeypatch.setattr(server, "prepare_linkedin", lambda *a, **kw: None)
    monkeypatch.setattr(browser_runtime, "installed_executable", lambda: "chrome-fake")
    monkeypatch.setattr(core, "spawn", lambda kind, argv, cwd, env, dry, args: calls.append((env, args)) or {"run_id": "r"})
    server.apply_jobs({"platform": "linkedin", "dry_run": False})
    env, args = calls[0]
    assert env["JOBHUB_DAILY_CAP"] == "5"
    assert type(args["limit"]) is int


def test_n6_a_malformed_queued_row_fails_alone_and_dispatch_continues(dispatch_env):
    _, launched = dispatch_env
    _queue_row("q-bad", "apply-linkedin", {"JOBHUB_DAILY_CAP": "5.0"})
    _queue_row("q-next", "childwork", {}, dry=1)
    assert core.dispatch_queue() == ["q-next"]
    assert [rid for rid, _ in launched] == ["q-next"]
    assert _not_started("q-bad")
    # Nothing is left to block the next dispatch pass.
    _queue_row("q-later", "childwork", {}, dry=1)
    assert core.dispatch_queue() == ["q-later"]


# ---------------------------------------------------------------- N7: a dead selected run still holds its slot
def test_n7_legacy_dispatch_counts_a_dead_run_whose_live_task_is_still_running(dispatch_env, monkeypatch):
    prof, launched = dispatch_env
    prof["limits"]["max_applies_per_day_total"] = 1
    with core.db() as c:  # a selected worker that died after its submission click; nobody read its status
        c.execute("INSERT INTO runs VALUES(?,?,?,?,?,?,?)",
                  ("sel-dead", "applications-selected", json.dumps({"lane": "career-1"}), core.now_iso(),
                   str(core.RUNS / "sel-dead.log"), 999999, 0))
    _add_task(501, "https://careers.example.invalid/501", state="running", result={}, run_id="sel-dead")
    monkeypatch.setattr(core, "_alive", lambda pid, log_path="": False)
    _queue_row("q-legacy", "apply-linkedin", {"JOBHUB_DAILY_CAP": "1"})
    assert core.dispatch_queue() == []
    assert launched == []
    assert _not_started("q-legacy")


# ---------------------------------------------------------------- N8: the current profile decides at start time
def test_n8_queued_legacy_worker_refused_when_live_permission_was_revoked(dispatch_env):
    prof, launched = dispatch_env
    prof["safety"]["confirmed_by_user"] = False
    _queue_row("q-revoked", "apply-linkedin", {"JOBHUB_DAILY_CAP": "5"})
    assert core.dispatch_queue() == []
    assert launched == [] and _not_started("q-revoked")


def test_n8_queued_legacy_worker_uses_the_stricter_current_cap(dispatch_env, monkeypatch):
    prof, launched = dispatch_env
    monkeypatch.setattr(core, "applied_today", lambda: 1)
    prof["limits"]["max_applies_per_day_total"] = 1  # lowered after the worker was queued with 5
    _queue_row("q-old-cap", "apply-linkedin", {"JOBHUB_DAILY_CAP": "5"})
    assert core.dispatch_queue() == []
    assert launched == [] and _not_started("q-old-cap")

    prof["limits"]["max_applies_per_day_total"] = 3
    _queue_row("q-lower", "apply-linkedin", {"JOBHUB_DAILY_CAP": "5"})
    assert core.dispatch_queue() == ["q-lower"]
    env = launched[0][1]
    assert env["JOBHUB_APPLY_REMAINING"] == "2" and env["JOBHUB_DAILY_CAP"] == "3"


# ---------------------------------------------------------------- N3: standalone career runner vs a running lane
def test_n3_standalone_career_runner_skips_a_vacancy_a_selected_lane_is_running(tmp_path, monkeypatch):
    prof = _profile(tmp_path, cap=20)
    monkeypatch.setattr(core, "missing_profile_fields", lambda _p: [])
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    monkeypatch.setattr(career_apply, "ROOT", tmp_path)
    with core.db() as db:
        ids = [db.execute("INSERT INTO jobs(source,url,title,company,location,status,score,matched) "
                          "VALUES('career',?,'Platform Engineer','Acme Corp','Pune, India','scored',80,'[]')",
                          (url,)).lastrowid
               for url in ("https://boards.example.invalid/acme/1", "https://careers.acme.example.invalid/jobs/1")]
    _add_task(ids[0], "https://boards.example.invalid/acme/1", state="running", result={}, run_id="sel-board")

    class PW:
        def __enter__(self):
            return object()

        def __exit__(self, *a):
            return False

    class Ctx:
        pages = []

        def set_default_timeout(self, ms):
            pass

        set_default_navigation_timeout = set_default_timeout

        def close(self):
            pass

    class Browser:
        def new_context(self, **k):
            return Ctx()

        def close(self):
            pass

    ran = []
    monkeypatch.setitem(sys.modules, "playwright.sync_api", types.SimpleNamespace(sync_playwright=lambda: PW()))
    monkeypatch.setattr(career_apply, "apply_one", lambda ctx, job, *a, **k: ran.append(job["id"]) or
                        {"job_id": job["id"], "status": "applied", "submission_attempted": True,
                         "submission_confirmed": True})
    monkeypatch.setattr(career_apply, "make_human", lambda *a: None)
    monkeypatch.setattr(career_apply, "make_account", lambda *a: None)
    monkeypatch.setattr(career_apply, "make_user_asker", lambda *a: None)
    monkeypatch.setattr(career_apply, "tailored_cover", lambda *a: "")
    job = {"id": ids[1], "url": "https://careers.acme.example.invalid/jobs/1", "title": "Platform Engineer",
           "company": "Acme Corp", "location": "Pune, India"}
    career_apply.run_batch(prof, [job], False, emit=lambda *a: None, pause=(0, 0),
                           launch_fn=lambda p, headless=True: Browser(), visible_fn=lambda p: Ctx())
    assert ran == []


# ---------------------------------------------------------------- N5 / N16: the LinkedIn bot's ledger and count
def _load_bot(monkeypatch):
    cfg = types.ModuleType("config")
    cfg.PERSONAL = {"resume_path": ""}
    cfg.SEARCH = {"max_applications": 5, "keywords": [], "location": "India"}
    cfg.WORK_AUTH, cfg.EDUCATION, cfg.EXPERIENCE, cfg.SAVED_ANSWERS = {}, {}, {}, {}
    monkeypatch.setitem(sys.modules, "config", cfg)
    spec = importlib.util.spec_from_file_location("linkedin_bot_r9b3", BOT_DIR / "linkedin_bot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "sleep", lambda *a, **kw: None)
    monkeypatch.setattr(mod, "close_extra_tabs", lambda d: None)
    return mod


class _Button:
    def __init__(self, clicks, name):
        self.clicks, self.name = clicks, name

    def click(self):
        self.clicks.append(self.name)


class _Driver:
    def __init__(self, bot):
        self.bot, self.clicks = bot, []

    def execute_script(self, *a):
        return []

    def find_element(self, by, sel):
        if "Submit application" in sel:
            return _Button(self.clicks, "submit")
        if "Dismiss" in sel:
            return _Button(self.clicks, "dismiss")
        raise self.bot.NoSuchElementException("missing")


@pytest.fixture
def bot(monkeypatch, tmp_path):
    mod = _load_bot(monkeypatch)
    monkeypatch.setenv("JOBHUB_STOP_FILE", str(tmp_path / "no-stop"))
    monkeypatch.setenv("JOBHUB_DB", str(core.DB_PATH))  # a non-default database (the test's own)
    monkeypatch.setenv("JOBHUB_DAILY_CAP", "1")
    monkeypatch.delenv("JOBHUB_APPLY_REMAINING", raising=False)
    with core.db():
        pass
    return mod


def _submits(mod, title):
    d = _Driver(mod)
    mod.handle_easy_apply_modal(d, title)
    return d.clicks.count("submit")


def test_n5_bot_records_each_submission_in_the_database_it_counts(bot):
    assert _submits(bot, "Engineer @ Alpha") == 1
    assert _submits(bot, "Engineer @ Beta") == 0  # cap one: the first submission now counts
    with core.db() as c:
        rows = [dict(r) for r in c.execute("SELECT url,status FROM applications")]
    assert rows == [{"url": "linkedin://applied/alpha/engineer", "status": "applied"}]
    assert bot._HALT


def test_n5_bot_stops_when_the_reservation_cannot_be_written(bot):
    with core.db() as c:
        c.execute("CREATE TRIGGER no_write BEFORE INSERT ON applications BEGIN SELECT RAISE(ABORT, 'disk full'); END")
    assert _submits(bot, "Engineer @ Alpha") == 0
    assert bot._HALT


def test_n5_bot_does_not_submit_when_the_reservation_is_ignored(bot, monkeypatch):
    monkeypatch.setenv("JOBHUB_DAILY_CAP", "5")
    _add_application("linkedin://applied/alpha/engineer", status="skipped", platform="linkedin")
    assert _submits(bot, "Engineer @ Alpha") == 0


def test_n5_bot_stops_when_the_outcome_cannot_be_recorded(bot, monkeypatch):
    monkeypatch.setenv("JOBHUB_DAILY_CAP", "5")
    with core.db() as c:
        c.execute("CREATE TRIGGER no_update BEFORE UPDATE ON applications BEGIN SELECT RAISE(ABORT, 'disk full'); END")
    assert _submits(bot, "Engineer @ Alpha") == 1
    assert bot._HALT
    with core.db() as c:  # the reservation still holds the slot
        assert c.execute("SELECT status FROM applications").fetchone()[0] == "unconfirmed"


def test_n5_bot_enforces_the_dispatched_allowance(bot, monkeypatch):
    monkeypatch.setenv("JOBHUB_DAILY_CAP", "10")
    monkeypatch.setenv("JOBHUB_APPLY_REMAINING", "1")
    assert _submits(bot, "Engineer @ Alpha") == 1
    assert _submits(bot, "Engineer @ Beta") == 0


def test_n16_bot_does_not_count_a_pre_submission_no_form_review(bot):
    # The hub does not count this task (no submission was attempted), so the bot must not either.
    _add_task(88, "https://example.invalid/no-form", state="needs_review",
              result={"status": "no_form", "submission_attempted": False})
    assert _submits(bot, "Engineer @ Alpha") == 1


def test_n16_bot_reports_a_refused_run_as_failed(bot, monkeypatch):
    bot.config.SEARCH["keywords"] = ["engineer"]

    class Card:
        pass

    class Drv:
        def execute_script(self, *a):
            return None

        def find_elements(self, *a):
            return [Card()]

        def quit(self):
            pass

    def refused(driver, card, titles):
        bot._HALT = "daily application cap reached"
        return False

    monkeypatch.setattr(bot, "get_driver", lambda: Drv())
    monkeypatch.setattr(bot, "linkedin_login", lambda d: True)
    monkeypatch.setattr(bot, "search_jobs", lambda d, k, **kw: None)
    monkeypatch.setattr(bot, "get_job_cards", lambda d: [Card()])
    monkeypatch.setattr(bot, "apply_to_job", refused)
    monkeypatch.setattr(bot, "save_log", lambda titles: None)
    with pytest.raises(SystemExit) as exc:
        bot.run_linkedin_bot()
    assert exc.value.code not in (None, 0)
