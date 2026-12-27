"""Round 9b fixes: dispatcher, STOP, legacy apply workers, launcher, search runs and resume updates
(review findings L3, L4, L6, L7, L11, A3, A5). Synthetic processes and data only; no browser, no job site."""
import importlib.util
import json
import os
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

import pytest
import yaml

import autopilot
import browser_runtime
import core
import resume
import server
import server_apply
import server_search

PASS = [sys.executable, "-c", "pass"]
BOT_DIR = Path(__file__).resolve().parents[1] / "tools" / "multi-platform-job-apply-bot"


@pytest.fixture(autouse=True)
def _stop_file(tmp_path, monkeypatch):
    monkeypatch.setattr(autopilot, "STOP_FILE", tmp_path / "STOP")


def _fake_running(monkeypatch, running: set):
    real = core.run_status
    real_exit = core._has_exit_file

    def fake(rid, tail=1):
        r = real(rid, tail)
        if r.get("queued") or "error" in r:
            return r
        r["running"] = rid in running
        return r

    monkeypatch.setattr(core, "run_status", fake)
    monkeypatch.setattr(core, "_has_exit_file",
                        lambda log_path: False if Path(str(log_path)).stem in running else real_exit(log_path))


def _profile(tmp_path, *, dry_default=True):
    pdf = tmp_path / "resume.pdf"
    pdf.write_bytes(b"%PDF-1.4\n")
    return {
        "applicant": {"name": "Test Candidate", "email": "candidate@example.invalid", "phone": "0000000000",
                      "location": "Remote", "resume_path": str(pdf)},
        "search": {"keywords": ["Software Engineer"], "locations": ["Remote"], "title_include": "engineer",
                   "title_exclude": "intern", "skills": ["old"]},
        "limits": {"max_applies_per_day_total": 3, "max_applies_per_run_per_platform": 5,
                   "delay_between_jobs_sec": 1, "delay_between_searches_sec": 1},
        "safety": {"confirmed_by_user": True, "dry_run_default": dry_default},
        "autopilot": {"career_apply_max_per_day": 40},
        "browser": {"headless": True},
    }


# ---------------------------------------------------------------- L3: legacy live apply vs selected live apply
def test_l3_legacy_live_apply_conflicts_with_every_selected_lane():
    live = core._profile_groups("apply-linkedin", {"platform": "linkedin", "limit": 2, "dry_run": False})
    for lane in ("career-1", "career-2", "board"):
        assert live & core._profile_groups("applications-selected", {"lane": lane}), lane
    # A preview legacy run keeps its old groups.
    assert core._profile_groups("apply-linkedin", {"platform": "linkedin", "dry_run": True}) == {"linkedin", "board"}


def test_l3_dispatcher_never_overlaps_legacy_live_and_selected_live(monkeypatch):
    running = set()
    _fake_running(monkeypatch, running)
    selected = core.spawn("applications-selected", PASS, core.ROOT, {}, False, {"lane": "career-1", "dry_run": False})
    assert "queued" not in selected
    running.add(selected["run_id"])
    legacy = core.spawn("apply-linkedin", PASS, core.ROOT, {}, False, {"platform": "linkedin", "limit": 1, "dry_run": False})
    assert legacy.get("queued") is True
    running.discard(selected["run_id"])
    assert core.dispatch_queue() == [legacy["run_id"]]
    running.add(legacy["run_id"])
    other = core.spawn("applications-selected", PASS, core.ROOT, {}, False, {"lane": "career-2", "dry_run": False})
    assert other.get("queued") is True


@pytest.fixture
def legacy_env(tmp_path, monkeypatch):
    prof = _profile(tmp_path)
    monkeypatch.setattr(autopilot, "platform_blocked", lambda _pl: None)
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(core, "applied_today", lambda: 1)
    monkeypatch.setattr(core, "missing_profile_fields", lambda _p: [])
    monkeypatch.setattr(core, "load_profile", lambda: prof)
    monkeypatch.setattr(server, "_has_session", lambda _pl: True)
    monkeypatch.setattr(server, "prepare_linkedin", lambda *a, **kw: None)
    monkeypatch.setattr(server, "_write_job_automation_config", lambda *a, **kw: None)
    monkeypatch.setattr(browser_runtime, "installed_executable", lambda: "chrome-fake")
    return prof


def test_l3_apply_jobs_records_mode_and_daily_cap_for_the_dispatcher(legacy_env, monkeypatch):
    calls = []
    monkeypatch.setattr(core, "spawn", lambda kind, argv, cwd, env, dry, args: calls.append((kind, env, dry, args)) or {"run_id": "r"})
    server.apply_jobs({"platform": "linkedin", "dry_run": False})
    kind, env, dry, args = calls[0]
    assert (kind, dry, args["dry_run"]) == ("apply-linkedin", False, False)
    assert env["JOBHUB_DAILY_CAP"] == "3"
    assert env["JOBHUB_STOP_FILE"] == str(autopilot.STOP_FILE)


def _queue_row(rid, kind, env, dry=0, args=None):
    with core.db() as c:
        c.execute("INSERT INTO run_queue(id,kind,argv,cwd,env,dry_run,args,parent,queued_at) VALUES(?,?,?,?,?,?,?,?,?)",
                  (rid, kind, json.dumps(["py"]), ".", json.dumps(env), dry, json.dumps(args or {}), "", core.now_iso()))


def test_l3_queued_legacy_worker_recomputes_its_allowance_when_it_starts(monkeypatch, tmp_path):
    # The dispatcher reloads the profile when a queued live worker starts (N8): give it one that still allows live runs.
    monkeypatch.setattr(core, "load_profile", lambda: _profile(tmp_path))
    monkeypatch.setattr(core, "missing_profile_fields", lambda _p: [])
    launched = []
    monkeypatch.setattr(core, "_launch", lambda rid, kind, argv, cwd, env, dry, args: launched.append((rid, dict(env))) or {})
    monkeypatch.setattr(core, "running_runs", lambda: [])
    monkeypatch.setattr(core, "applied_today", lambda: 3)
    _queue_row("q-full", "apply-linkedin", {"JOBHUB_DAILY_CAP": "3"})
    assert core.dispatch_queue() == []
    assert launched == []
    st = core.run_status("q-full")
    assert st["running"] is False and core.queue_position("q-full") == 0
    assert any("daily application cap" in line.lower() for line in st["log_tail"])

    monkeypatch.setattr(core, "applied_today", lambda: 1)
    _queue_row("q-two-left", "apply-linkedin", {"JOBHUB_DAILY_CAP": "3"})
    assert core.dispatch_queue() == ["q-two-left"]
    assert launched[0][1]["JOBHUB_APPLY_REMAINING"] == "2"


# ---------------------------------------------------------------- L3/L4: legacy LinkedIn final checks before submit
def _load_linkedin_bot(monkeypatch):
    cfg = types.ModuleType("config")
    cfg.PERSONAL = {"resume_path": ""}
    cfg.SEARCH = {"max_applications": 5, "keywords": [], "location": "India"}
    cfg.WORK_AUTH, cfg.EDUCATION, cfg.EXPERIENCE, cfg.SAVED_ANSWERS = {}, {}, {}, {}
    monkeypatch.setitem(sys.modules, "config", cfg)
    spec = importlib.util.spec_from_file_location("linkedin_bot_r9b", BOT_DIR / "linkedin_bot.py")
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


def test_l4_legacy_linkedin_checks_stop_right_before_submit(monkeypatch, tmp_path):
    bot = _load_linkedin_bot(monkeypatch)
    stop = tmp_path / "STOP-legacy"
    monkeypatch.setenv("JOBHUB_STOP_FILE", str(stop))
    monkeypatch.delenv("JOBHUB_DAILY_CAP", raising=False)
    driver = _Driver(bot)
    assert bot.handle_easy_apply_modal(driver, "Engineer @ Example") is True
    assert driver.clicks == ["submit"]

    stop.write_text("paused")
    driver = _Driver(bot)
    assert bot.handle_easy_apply_modal(driver, "Engineer @ Example") is False
    assert "submit" not in driver.clicks


def test_l3_legacy_linkedin_rechecks_the_daily_cap_before_each_submit(monkeypatch, tmp_path):
    bot = _load_linkedin_bot(monkeypatch)
    monkeypatch.setenv("JOBHUB_STOP_FILE", str(tmp_path / "no-stop"))
    monkeypatch.setenv("JOBHUB_DB", str(core.DB_PATH))
    monkeypatch.setenv("JOBHUB_DAILY_CAP", "1")
    with core.db() as c:  # a selected run spent the last slot after this worker started
        c.execute("INSERT INTO applications(platform,title,company,location,url,status,at) VALUES(?,?,?,?,?,?,?)",
                  ("career", "Engineer", "Other", "", "https://example.invalid/1", "applied", core.now_iso()))
    driver = _Driver(bot)
    assert bot.handle_easy_apply_modal(driver, "Engineer @ Example") is False
    assert "submit" not in driver.clicks


# ---------------------------------------------------------------- L4: STOP vs dispatch registration
def test_l4_stop_written_during_dispatch_still_cancels_the_new_legacy_run(monkeypatch):
    registered, cancelled = [], []
    monkeypatch.setattr(core, "running_runs", lambda: list(registered))
    monkeypatch.setattr(core, "run_status", lambda rid, tail=0: {"run_id": rid, "kind": "apply-linkedin",
                                                                 "running": True, "dry_run": False})
    monkeypatch.setattr(core, "cancel_run", lambda rid: cancelled.append(rid) or {"cancelled": True})
    stopper = []

    def conflict(kind, exclude="", args=None):
        # STOP arrives after the per-row recheck, during conflict resolution, before _launch.
        t = threading.Thread(target=lambda: stopper.append(server_apply.autopilot_stop({"on": True})))
        t.start()
        stopper.append(t)
        time.sleep(0.4)
        return ""

    def launch(rid, kind, argv, cwd, env, dry, args):
        time.sleep(0.2)
        registered.append(rid)
        return {}

    monkeypatch.setattr(core, "running_conflict", conflict)
    monkeypatch.setattr(core, "_launch", launch)
    _queue_row("q-live", "apply-linkedin", {})
    assert core.dispatch_queue() == ["q-live"]
    stopper[0].join(timeout=20)
    assert autopilot.stopped()
    assert cancelled == ["q-live"]


# ---------------------------------------------------------------- L6: launch failure raises from spawn()
def test_l6_spawn_raises_on_os_launch_failure_and_leaves_no_live_run(monkeypatch):
    def boom(*a, **kw):
        raise OSError("exec format error")

    monkeypatch.setattr(core.subprocess, "Popen", boom)
    with pytest.raises(OSError):
        core.spawn("applications-selected", PASS, core.ROOT, {}, True, {"lane": "career-1"})
    with core.db() as c:
        assert c.execute("SELECT COUNT(*) FROM run_queue").fetchone()[0] == 0
        rows = [dict(r) for r in c.execute("SELECT id FROM runs")]
    assert all(core.run_status(r["id"], 0)["running"] is False for r in rows)
    assert core.running_runs() == []


# ---------------------------------------------------------------- L7: coordinator children survive its exit
def _wait(pred, timeout=40.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.2)
    return False


def test_l7_children_queued_by_a_short_lived_coordinator_survive_its_normal_exit(tmp_path):
    hub = str(Path(core.__file__).resolve().parent)
    child = [sys.executable, "-c", "import time; time.sleep(60)"]
    script = ("import sys; sys.path.insert(0, %r); import core\n"
              "for _ in range(2):\n"
              "    print(core.spawn('childwork', %r, %r, {}, True, {}), flush=True)\n") % (hub, child, str(tmp_path))
    env = {"JOBHUB_DB": str(core.DB_PATH), "JOBHUB_RUNS_DIR": str(core.RUNS),
           "JOBHUB_SECRETS_DIR": str(tmp_path / "sec"), "JOBHUB_DEFER_DISPATCH": "1"}
    coord = core.spawn("search-global", [sys.executable, "-c", script], tmp_path, env, True, {})
    assert _wait(lambda: core.run_status(coord["run_id"], 0)["running"] is False)
    assert core.run_status(coord["run_id"], 0)["exit_code"] == 0
    with core.db() as c:
        kids = [r[0] for r in c.execute("SELECT id FROM run_queue WHERE kind='childwork' UNION "
                                        "SELECT id FROM runs WHERE kind='childwork'")]
    assert len(kids) == 2
    try:
        # Both children must still be pending or alive after the coordinator's launcher cleaned up.
        assert all(core.run_status(k, 0).get("queued") or core.run_status(k, 0)["running"] for k in kids)
        core.dispatch_queue()  # the long-lived dispatcher (server queue loop) starts them
        time.sleep(1.0)
        assert all(core.run_status(k, 0)["running"] for k in kids)
    finally:
        for k in kids:
            core.cancel_run(k)


def test_l7_search_and_post_scan_coordinators_defer_child_dispatch(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(core, "spawn", lambda kind, argv, cwd, env, dry, args: calls.append((kind, env, dry, args)) or {"run_id": "r"})
    monkeypatch.setattr(core, "load_profile", lambda: _profile(tmp_path, dry_default=True))
    server_search.global_search({"auto_apply": True})
    server_search.scan_hiring_posts({"auto_apply": True, "queries": ["hiring x"]})
    assert [c[1].get("JOBHUB_DEFER_DISPATCH") for c in calls] == ["1", "1"]


# ---------------------------------------------------------------- L11: three apply browsers at most
@pytest.mark.parametrize("value,expected", [("9", 3), ("3", 3), ("2", 2), ("1", 1)])
def test_l11_apply_slots_env_is_clamped_to_three(tmp_path, value, expected):
    hub = str(Path(core.__file__).resolve().parent)
    env = {**os.environ, "JOBHUB_APPLY_SLOTS": value, "JOBHUB_DB": str(tmp_path / "x.db"),
           "JOBHUB_RUNS_DIR": str(tmp_path / "runs"), "JOBHUB_SECRETS_DIR": str(tmp_path / "sec")}
    out = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {hub!r}); import core; print(core.APPLY_SLOTS)"],
                         env=env, capture_output=True, text=True, timeout=60)
    assert out.stdout.strip() == str(expected), out.stderr


# ---------------------------------------------------------------- A3: resume update keeps the owner's safety switch
def test_a3_resume_update_merges_into_the_current_profile(tmp_path, monkeypatch):
    path = tmp_path / "profile.yaml"
    path.write_text(yaml.safe_dump(_profile(tmp_path, dry_default=False), sort_keys=False))
    monkeypatch.setattr(core, "PROFILE_PATH", path)
    monkeypatch.delenv("JOBHUB_PROFILE", raising=False)

    def slow_suggest(p, use_llm=True):
        cur = yaml.safe_load(path.read_text())
        cur["safety"]["dry_run_default"] = True  # the owner switches back to preview meanwhile
        path.write_text(yaml.safe_dump(cur, sort_keys=False))
        return {"applicant": {}, "search": {"skills": ["python", "sql"]}, "via": "rules"}

    monkeypatch.setattr(resume, "suggest_profile", slow_suggest)
    res = server_apply.resume_to_profile({"apply": True})
    assert res["applied"] is True and "search.skills" in res["changed"]
    saved = yaml.safe_load(path.read_text())
    assert saved["safety"]["dry_run_default"] is True
    assert saved["search"]["skills"] == ["python", "sql"]


# ---------------------------------------------------------------- A5: search run dry flag follows the application mode
@pytest.mark.parametrize("args,dry_default,expected", [
    ({"auto_apply": True, "dry_run": False}, True, False),
    ({"auto_apply": True}, False, False),
    ({"auto_apply": True}, True, True),
    ({"auto_apply": False, "dry_run": False}, False, True),
    ({}, False, True),
])
def test_a5_global_search_registers_the_real_application_mode(monkeypatch, tmp_path, args, dry_default, expected):
    calls = []
    monkeypatch.setattr(core, "spawn", lambda kind, argv, cwd, env, dry, opts: calls.append((dry, opts)) or {"run_id": "r"})
    monkeypatch.setattr(core, "load_profile", lambda: _profile(tmp_path, dry_default=dry_default))
    server_search.global_search(dict(args))
    dry, opts = calls[0]
    assert dry is expected
    if args.get("auto_apply") and expected:
        assert opts["dry_run"] is True  # a preview search can never turn live later


def test_a5_global_search_rejects_a_bad_dry_run_value(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "spawn", lambda *a: pytest.fail("must not spawn"))
    monkeypatch.setattr(core, "load_profile", lambda: _profile(tmp_path))
    assert "error" in server_search.global_search({"auto_apply": True, "dry_run": "false"})


# ---------------------------------------------------------------- review pass 3 (C1): legacy bots count uncertain sends
def _add_unconfirmed_today(n=1):
    with core.db() as c:
        for i in range(n):
            c.execute("INSERT INTO applications(platform,title,company,location,url,status,at) VALUES(?,?,?,?,?,?,?)",
                      ("career", "Engineer", "Other", "", f"https://example.invalid/u{i}", "unconfirmed", core.now_iso()))


def test_c1_queued_legacy_worker_counts_unconfirmed_submissions(monkeypatch):
    launched = []
    monkeypatch.setattr(core, "_launch", lambda rid, kind, argv, cwd, env, dry, args: launched.append(rid) or {})
    monkeypatch.setattr(core, "running_runs", lambda: [])
    monkeypatch.setattr(core, "applied_today", lambda: 0)
    _add_unconfirmed_today()
    _queue_row("q-unconfirmed", "apply-linkedin", {"JOBHUB_DAILY_CAP": "1"})
    assert core.dispatch_queue() == []
    assert launched == []


def test_c1_apply_jobs_counts_unconfirmed_submissions(legacy_env, monkeypatch):
    calls = []
    monkeypatch.setattr(core, "spawn", lambda *a, **kw: calls.append(a) or {"run_id": "r"})
    _add_unconfirmed_today(2)  # applied_today is 1 in legacy_env, the cap is 3
    out = server.apply_jobs({"platform": "linkedin", "dry_run": False})
    assert out.get("error") == "daily application cap reached" and calls == []


def test_c1_legacy_linkedin_counts_unconfirmed_before_submit(monkeypatch, tmp_path):
    bot = _load_linkedin_bot(monkeypatch)
    monkeypatch.setenv("JOBHUB_STOP_FILE", str(tmp_path / "no-stop"))
    monkeypatch.setenv("JOBHUB_DB", str(core.DB_PATH))
    monkeypatch.setenv("JOBHUB_DAILY_CAP", "1")
    _add_unconfirmed_today()
    driver = _Driver(bot)
    assert bot.handle_easy_apply_modal(driver, "Engineer @ Example") is False
    assert "submit" not in driver.clicks


def test_c1_legacy_linkedin_counts_an_interrupted_live_task_before_submit(monkeypatch, tmp_path):
    # OpenQodex on the C1 fix: a live task a stopped run left in needs_review (no application row) holds its slot too.
    bot = _load_linkedin_bot(monkeypatch)
    monkeypatch.setenv("JOBHUB_STOP_FILE", str(tmp_path / "no-stop"))
    monkeypatch.setenv("JOBHUB_DB", str(core.DB_PATH))
    monkeypatch.setenv("JOBHUB_DAILY_CAP", "1")
    now = core.now_iso()
    with core.db() as c:
        c.execute("INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,previous_status,"
                  "created_at,updated_at,result) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                  ("b-int", 77, "r-int", "career", "https://example.invalid/interrupted", 0, "needs_review", "scored",
                   now, now, json.dumps({"status": "needs_review"})))
    driver = _Driver(bot)
    assert bot.handle_easy_apply_modal(driver, "Engineer @ Example") is False
    assert "submit" not in driver.clicks
