"""Tests for Round 9 apply lanes (career-1, career-2, career-3, board, email coexistence, concurrent caps)."""
from concurrent.futures import ThreadPoolExecutor
import json
import sys
import threading
from types import SimpleNamespace

import pytest

import autopilot
import career_apply
import core
import selected_apply

PASS = [sys.executable, "-c", "pass"]


def _fake_running(monkeypatch, running: set):
    """Pretend the runs whose ids are in `running` are still executing; everything else has finished."""
    real = core.run_status
    real_exit = core._has_exit_file

    def fake(rid, tail=1):
        r = real(rid, tail)
        if r.get("queued") or "error" in r:
            return r
        r["running"] = rid in running
        return r

    def fake_exit(log_path):
        from pathlib import Path
        return False if Path(str(log_path)).stem in running else real_exit(log_path)

    monkeypatch.setattr(core, "run_status", fake)
    monkeypatch.setattr(core, "_has_exit_file", fake_exit)


@pytest.fixture
def candidate(tmp_path, monkeypatch):
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4 fixture document")
    profile = {
        "applicant": {"name": "Example Applicant", "email": "candidate@example.test", "resume_path": str(resume)},
        "compensation": {"current_ctc_inr": 0, "notice_period_days": 0},
        "safety": {"dry_run_default": True, "confirmed_by_user": True},
        "limits": {"max_applies_per_day_total": 20, "max_applies_per_run_per_platform": 5},
        "autopilot": {"career_apply_max_per_run": 5, "career_apply_max_per_day": 40},
    }
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(core, "load_profile", lambda: profile)
    monkeypatch.setattr(core, "applied_today", lambda: 0)
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    monkeypatch.setattr(autopilot, "platform_blocked", lambda _: "")
    monkeypatch.setattr(core, "run_status", lambda *a, **kw: {"running": True, "state": "running"})
    spawned = []

    def spawn(kind, argv, cwd, env, dry_run, args):
        run = {"run_id": f"selected-{len(spawned) + 1}", "dry_run": dry_run}
        spawned.append({"kind": kind, "argv": argv, "env": env, "args": args, **run})
        return dict(run)

    monkeypatch.setattr(core, "spawn", spawn)
    profile["_spawned"] = spawned
    with core.db():
        pass
    return profile


def _add_job(url, *, source="career", title=None, company="ExampleCo", status="scored"):
    title = f"Software Engineer {url.rsplit('/', 1)[-1]}" if title is None else title
    with core.db() as db:
        return db.execute(
            "INSERT INTO jobs(source,url,title,company,status,score,matched) VALUES(?,?,?,?,?,80,'[]')",
            (source, url, title, company, status),
        ).lastrowid


def _add_applied_today(n, *, platform="linkedin"):
    with core.db() as db:
        for i in range(n):
            db.execute("INSERT INTO applications(platform,title,company,location,url,status,at) VALUES(?,?,?,?,?,'applied',?)",
                       (platform, "Eng", "Co", "IN", f"https://www.linkedin.com/jobs/view/past-{i}", core.now_iso()))


def _tasks():
    with core.db() as db:
        return [dict(r) for r in db.execute("SELECT * FROM application_tasks ORDER BY id")]


# ---------------------------------------------------------------- a. groups table
@pytest.mark.parametrize("kind,args,expected", [
    ("applications-selected", {"lane": "career-1"}, {"career-apply"}),
    ("applications-selected", {"lane": "career-2"}, {"career-apply-2"}),
    ("applications-selected", {"lane": "career-3"}, {"career-apply-3"}),
    ("applications-selected", {"lane": "board"}, {"linkedin", "naukri", "board"}),
    ("applications-selected", json.dumps({"lane": "career-1"}), {"career-apply"}),
    ("applications-selected", json.dumps({"lane": "career-2"}), {"career-apply-2"}),
    ("applications-selected", json.dumps({"lane": "board"}), {"linkedin", "naukri", "board"}),
    ("applications-selected", None, {"career-apply", "linkedin", "naukri"}),
    ("applications-selected", {}, {"career-apply", "linkedin", "naukri"}),
    ("applications-selected", "{bad-json", {"career-apply", "linkedin", "naukri"}),
    ("applications-selected", "null", {"career-apply", "linkedin", "naukri"}),
    ("autopilot-selected", {"lane": "career-1"}, {"career-apply"}),
    ("autopilot-selected", {"lane": "career-2"}, {"career-apply-2"}),
    ("autopilot-selected", {"lane": "board"}, {"linkedin", "naukri", "board"}),
    ("autopilot-selected", None, {"career-apply", "career-apply-2", "career-apply-3", "linkedin", "naukri", "board"}),
    ("autopilot", None, {"autopilot", "naukri", "linkedin", "career-apply", "career-apply-2", "career-apply-3", "board", "hr-email"}),
    ("autopilot", "{not-json", {"autopilot", "naukri", "linkedin", "career-apply", "career-apply-2", "career-apply-3", "board", "hr-email"}),
    ("apply-linkedin", None, {"linkedin", "board"}),
    ("apply-naukri", None, {"naukri", "board"}),
    ("apply-indeed", None, {"indeed"}),
    ("career-apply", None, {"career-apply"}),
    ("posts", None, {"linkedin"}),
    ("prepare-linkedin", None, {"linkedin"}),
    ("login-linkedin", None, {"linkedin"}),
    ("login-naukri", None, {"naukri"}),
    ("naukri-resume", None, {"naukri"}),
    ("task-send_hr_emails", None, {"hr-email"}),
    ("autopilot-email", None, {"hr-email"}),
    ("search-global", None, set()),
])
def test_profile_groups_lane_table(kind, args, expected):
    assert core._profile_groups(kind, args) == expected


def test_profile_group_helper_accepts_args():
    assert core._profile_group("applications-selected", {"lane": "career-1"}) == "career-apply"
    assert core._profile_group("applications-selected", {"lane": "career-2"}) == "career-apply-2"
    assert core._profile_group("applications-selected", {"lane": "board"}) == "board+linkedin+naukri"


# ---------------------------------------------------------------- b. dispatcher conflicts
def _spawn_lane(kind, lane=None):
    args = {"lane": lane} if lane else {}
    return core.spawn(kind, PASS, core.ROOT, {}, True, args)


def test_is_apply_kind_helper():
    for kind in (
        "applications-selected",
        "applications-selected-v2",
        "career-apply",
        "career-apply-2",
        "apply-linkedin",
        "apply-naukri",
        "apply-indeed",
    ):
        assert core._is_apply_kind(kind) is True, kind
    for kind in (
        "autopilot",
        "autopilot-selected",
        "autopilot-email",
        "task-send_hr_emails",
        "hr-pune",
        "search-global",
        "posts",
        "posts-free",
        "login-linkedin",
        "login-naukri",
        "naukri-resume",
        "prepare-linkedin",
        "",
    ):
        assert core._is_apply_kind(kind) is False, kind


def test_two_apply_lanes_and_email_run_together_while_third_and_duplicates_wait(monkeypatch):
    running = set()
    _fake_running(monkeypatch, running)

    c1 = _spawn_lane("applications-selected", "career-1")
    c2 = _spawn_lane("applications-selected", "career-2")
    bd = _spawn_lane("applications-selected", "board")
    em = _spawn_lane("task-send_hr_emails")
    for r in (c1, c2, bd, em):
        assert "queued" not in r, r
        running.add(r["run_id"])

    # Another apply lane (career-3) waits for APPLY_SLOTS (3); duplicate profiles also wait.
    c3 = _spawn_lane("applications-selected", "career-3")
    c1_dup = _spawn_lane("applications-selected", "career-1")
    bd_dup = _spawn_lane("applications-selected", "board")
    posts = _spawn_lane("posts")
    login_li = _spawn_lane("login-linkedin")
    apply_li = _spawn_lane("apply-linkedin")
    assert all(r.get("queued") is True for r in (c3, c1_dup, bd_dup, posts, login_li, apply_li))

    # Running conflict checks with args also report exact collisions.
    assert core.running_conflict("applications-selected", args={"lane": "career-1"}) == c1["run_id"]
    assert core.running_conflict("applications-selected", args={"lane": "career-3"}) == ""
    assert core.running_conflict("applications-selected", args={"lane": "board"}) == bd["run_id"]
    assert core.running_conflict("apply-linkedin") == bd["run_id"]
    assert core.running_conflict("posts") == bd["run_id"]
    assert core.running_conflict("login-linkedin") == bd["run_id"]
    assert core.running_conflict("search-global") == ""

    # Free career-1 -> queued career-3 starts (third apply slot) while duplicate career-1 & board-blocked runs wait.
    running.discard(c1["run_id"])
    started = core.dispatch_queue()
    assert started == [c3["run_id"]]


def test_apply_slots_queues_third_lane_and_starts_after_exit_file(monkeypatch):
    import time
    from pathlib import Path

    assert core.APPLY_SLOTS == 3
    running = set()
    _fake_running(monkeypatch, running)

    # Queue board, career-1, career-2, career-3 in order before dispatching.
    orig_dispatch = core._dispatch_queue_locked
    monkeypatch.setattr(core, "_dispatch_queue_locked", lambda: [])
    bd = _spawn_lane("applications-selected", "board")
    c1 = _spawn_lane("applications-selected", "career-1")
    c2 = _spawn_lane("applications-selected", "career-2")
    c3 = _spawn_lane("applications-selected", "career-3")
    assert all(r.get("queued") is True for r in (bd, c1, c2, c3))
    monkeypatch.setattr(core, "_dispatch_queue_locked", orig_dispatch)

    started = core.dispatch_queue()
    assert started == [bd["run_id"], c1["run_id"], c2["run_id"]]
    running.update(started)
    assert core.queue_position(c3["run_id"]) == 1

    # Wait for board's real `python -c pass` process to write its .exit file, then reveal it.
    with core.db() as db:
        bd_log = db.execute("SELECT log FROM runs WHERE id=?", (bd["run_id"],)).fetchone()["log"]
    exit_file = Path(str(bd_log) + ".exit")
    deadline = time.monotonic() + 5.0
    while not exit_file.exists() and time.monotonic() < deadline:
        time.sleep(0.02)
    assert exit_file.exists()

    running.discard(bd["run_id"])
    started_next = core.dispatch_queue()
    assert started_next == [c3["run_id"]]
    running.add(c3["run_id"])
    assert set(core.running_runs()) == {c1["run_id"], c2["run_id"], c3["run_id"]}


def test_three_company_lanes_run_together_while_fourth_waits_and_board_never_duplicates(monkeypatch):
    running = set()
    _fake_running(monkeypatch, running)

    lanes = [_spawn_lane("applications-selected", lane) for lane in ("career-1", "career-2", "career-3")]
    assert all("queued" not in r for r in lanes)
    running.update(r["run_id"] for r in lanes)
    assert set(core.running_runs()) == {r["run_id"] for r in lanes}

    # A 4th apply run (board) waits for the apply slots; the three lanes use three distinct profile groups.
    bd = _spawn_lane("applications-selected", "board")
    assert bd.get("queued") is True
    groups = [core._profile_groups("applications-selected", {"lane": l}) for l in ("career-1", "career-2", "career-3")]
    assert groups == [{"career-apply"}, {"career-apply-2"}, {"career-apply-3"}]
    assert not set().union(*groups) & core._profile_groups("applications-selected", {"lane": "board"})

    # Once a slot frees, board starts; no second board run, LinkedIn or Naukri run may overlap it.
    running.discard(lanes[0]["run_id"])
    assert core.dispatch_queue() == [bd["run_id"]]
    running.add(bd["run_id"])
    dups = [_spawn_lane("applications-selected", "board"), _spawn_lane("apply-linkedin"), _spawn_lane("apply-naukri")]
    assert all(r.get("queued") is True for r in dups)
    assert core.running_conflict("applications-selected", args={"lane": "board"}) == bd["run_id"]


def test_two_company_lanes_run_together(monkeypatch):
    running = set()
    _fake_running(monkeypatch, running)

    c1 = _spawn_lane("applications-selected", "career-1")
    c2 = _spawn_lane("applications-selected", "career-2")
    assert "queued" not in c1 and "queued" not in c2
    running.update({c1["run_id"], c2["run_id"]})
    assert set(core.running_runs()) == {c1["run_id"], c2["run_id"]}


def test_non_apply_kinds_not_limited_by_apply_slots_and_bypass_waiting_apply(monkeypatch):
    running = set()
    _fake_running(monkeypatch, running)

    c1 = _spawn_lane("applications-selected", "career-1")
    c2 = _spawn_lane("applications-selected", "career-2")
    c3 = _spawn_lane("applications-selected", "career-3")
    assert "queued" not in c1 and "queued" not in c2 and "queued" not in c3
    running.update({c1["run_id"], c2["run_id"], c3["run_id"]})

    # Fourth apply run sits queued, and must NOT add blockers to `waiting` for non-apply runs behind it.
    bd = _spawn_lane("applications-selected", "board")
    assert bd.get("queued") is True

    for non_apply in ("task-send_hr_emails", "hr-pune", "search-global", "posts-free"):
        r = _spawn_lane(non_apply)
        assert "queued" not in r, (non_apply, r)
        running.add(r["run_id"])
    assert core.queue_position(bd["run_id"]) == 1


def test_legacy_career_apply_and_apply_linkedin_count_as_apply_slots(monkeypatch):
    running = set()
    _fake_running(monkeypatch, running)

    legacy_ca = _spawn_lane("career-apply")
    legacy_li = _spawn_lane("apply-linkedin")
    assert "queued" not in legacy_ca and "queued" not in legacy_li
    running.update({legacy_ca["run_id"], legacy_li["run_id"]})

    # career-2 has a disjoint profile group from both and takes the third slot; career-3 is blocked only by APPLY_SLOTS.
    c2 = _spawn_lane("applications-selected", "career-2")
    assert "queued" not in c2
    running.add(c2["run_id"])
    c3 = _spawn_lane("applications-selected", "career-3")
    assert c3.get("queued") is True


def test_autopilot_waiting_for_child_counts_only_child(monkeypatch):
    running = set()
    _fake_running(monkeypatch, running)

    ap = _spawn_lane("autopilot")
    assert "queued" not in ap
    running.add(ap["run_id"])

    monkeypatch.setenv("JOBHUB_RUN_ID", ap["run_id"])
    child1 = _spawn_lane("applications-selected", "career-1")
    assert "queued" not in child1
    running.add(child1["run_id"])

    child2 = _spawn_lane("applications-selected", "career-2")
    assert "queued" not in child2
    running.add(child2["run_id"])

    child3 = _spawn_lane("applications-selected", "career-3")
    assert "queued" not in child3
    running.add(child3["run_id"])

    child4 = _spawn_lane("applications-selected", "board")
    assert child4.get("queued") is True

    # At APPLY_SLOTS=1, autopilot still does not consume the apply slot, while its running children do.
    monkeypatch.setattr(core, "APPLY_SLOTS", 1)
    running.discard(child1["run_id"])
    assert core.dispatch_queue() == []  # child2 and child3 still hold apply slots
    running.discard(child2["run_id"])
    assert core.dispatch_queue() == []  # child3 still holds the 1 apply slot
    running.discard(child3["run_id"])
    assert core.dispatch_queue() == [child4["run_id"]]


@pytest.mark.parametrize("slots", [1, 3])
def test_apply_slots_override_one_and_three(monkeypatch, slots):
    monkeypatch.setattr(core, "APPLY_SLOTS", slots)
    running = set()
    _fake_running(monkeypatch, running)

    c1 = _spawn_lane("applications-selected", "career-1")
    if slots == 1:
        assert "queued" not in c1
        running.add(c1["run_id"])
        c2 = _spawn_lane("applications-selected", "career-2")
        bd = _spawn_lane("applications-selected", "board")
        assert c2.get("queued") is True and bd.get("queued") is True
        running.discard(c1["run_id"])
        assert core.dispatch_queue() == [c2["run_id"]]
    else:
        running.add(c1["run_id"])
        c2 = _spawn_lane("applications-selected", "career-2")
        running.add(c2["run_id"])
        bd = _spawn_lane("applications-selected", "board")
        assert all("queued" not in r for r in (c1, c2, bd))
        running.add(bd["run_id"])
        fourth = _spawn_lane("apply-indeed")
        assert fourth.get("queued") is True


def test_autopilot_excludes_all_lanes_unless_spawned_as_child(monkeypatch):
    running = set()
    _fake_running(monkeypatch, running)
    ap = _spawn_lane("autopilot")
    assert "queued" not in ap
    running.add(ap["run_id"])

    # Outsider lane runs wait for autopilot.
    for lane in ("career-1", "career-2", "career-3", "board"):
        outsider = _spawn_lane("applications-selected", lane)
        assert outsider.get("queued") is True
        assert core.running_conflict("applications-selected", args={"lane": lane}) == ap["run_id"]

    # Child lane runs spawned by autopilot pass via the parent rule (up to APPLY_SLOTS = 3).
    monkeypatch.setenv("JOBHUB_RUN_ID", ap["run_id"])
    c1 = _spawn_lane("applications-selected", "career-1")
    assert "queued" not in c1
    running.add(c1["run_id"])
    c2 = _spawn_lane("applications-selected", "career-2")
    assert "queued" not in c2
    running.add(c2["run_id"])
    c3 = _spawn_lane("applications-selected", "career-3")
    assert "queued" not in c3
    running.add(c3["run_id"])
    bd = _spawn_lane("applications-selected", "board")
    assert bd.get("queued") is True


def test_max_parallel_limits_total_even_across_lanes_and_helpers(monkeypatch):
    monkeypatch.setattr(core, "MAX_PARALLEL", 4)
    running = set()
    _fake_running(monkeypatch, running)

    for kind, lane in (
        ("applications-selected", "career-1"),
        ("applications-selected", "career-2"),
        ("task-send_hr_emails", None),
        ("posts", None),
    ):
        r = _spawn_lane(kind, lane)
        assert "queued" not in r, r
        running.add(r["run_id"])

    fifth = _spawn_lane("search-global")
    assert fifth.get("queued") is True
    assert fifth["position"] == 1


# ---------------------------------------------------------------- c. enqueue splitting
def test_enqueue_mixed_selection_splits_into_three_lanes(candidate):
    c_ids = [_add_job(f"https://careers.example.com/jobs/{i}", source="career") for i in range(1, 4)]
    l_ids = [_add_job(f"https://www.linkedin.com/jobs/view/{100 + i}", source="linkedin") for i in range(1, 3)]
    n_ids = [_add_job("https://www.naukri.com/job-listings-engineer-example-201", source="naukri")]

    res = selected_apply.enqueue(candidate, [c_ids[0], l_ids[0], c_ids[1], n_ids[0], c_ids[2], l_ids[1]], True)

    spawned = candidate["_spawned"]
    assert len(spawned) == 4
    assert [s["args"]["lane"] for s in spawned] == ["board", "career-1", "career-2", "career-3"]
    assert [s["args"]["job_ids"] for s in spawned] == [l_ids + n_ids, [c_ids[0]], [c_ids[1]], [c_ids[2]]]
    for s in spawned:
        assert s["kind"] == "applications-selected"
        params = json.loads(s["argv"][2])
        # R9b L12: the board lane learns how much of the selection's career budget the company lanes hold.
        extra = {"career_reserved": 3} if s["args"]["lane"] == "board" else {}
        assert params == {"task_id": s["args"]["task_id"], "lane": s["args"]["lane"], **extra}

    # Response shape: first lane is board.
    assert res["run_id"] == spawned[0]["run_id"]
    assert res["task_id"] == spawned[0]["args"]["task_id"]
    assert res["jobs"] == 6
    assert res["run_ids"] == [s["run_id"] for s in spawned]
    assert res["lanes"] == [
        {"lane": "board", "run_id": spawned[0]["run_id"], "task_id": spawned[0]["args"]["task_id"], "jobs": 3},
        {"lane": "career-1", "run_id": spawned[1]["run_id"], "task_id": spawned[1]["args"]["task_id"], "jobs": 1},
        {"lane": "career-2", "run_id": spawned[2]["run_id"], "task_id": spawned[2]["args"]["task_id"], "jobs": 1},
        {"lane": "career-3", "run_id": spawned[3]["run_id"], "task_id": spawned[3]["args"]["task_id"], "jobs": 1},
    ]

    # DB rows have distinct batch_id and matching run_id per lane.
    rows = _tasks()
    by_job = {r["job_id"]: r for r in rows}
    assert len({r["batch_id"] for r in rows}) == 4
    for idx, expected_job_group in enumerate([l_ids + n_ids, [c_ids[0]], [c_ids[1]], [c_ids[2]]]):
        bid = spawned[idx]["args"]["task_id"]
        rid = spawned[idx]["run_id"]
        for jid in expected_job_group:
            assert by_job[jid]["batch_id"] == bid
            assert by_job[jid]["run_id"] == rid


@pytest.mark.parametrize("dry", [True, False])
def test_enqueue_single_lane_matches_legacy_shape_and_params(candidate, dry):
    jid = _add_job("https://www.linkedin.com/jobs/view/501", source="linkedin")
    res = selected_apply.enqueue(candidate, [jid], dry)

    assert len(candidate["_spawned"]) == 1
    s = candidate["_spawned"][0]
    assert s["kind"] == "applications-selected"
    params = json.loads(s["argv"][2])
    # The lane travels with every batch (also a single-lane one): the worker needs it to pick a browser profile
    # directory that no other lane uses for its company-site fallback.
    assert list(params.keys()) == ["task_id", "lane"] and params["lane"] == "board"
    assert s["args"]["lane"] == "board"
    assert set(res.keys()) == {"run_id", "dry_run", "task_id", "jobs", "routes", "skipped", "note", "job_run_ids"}
    assert res["job_run_ids"] == {str(jid): s["run_id"]}  # R9b C2
    assert "lanes" not in res and "run_ids" not in res
    assert res["run_id"] == s["run_id"]
    assert res["task_id"] == params["task_id"]
    assert res["jobs"] == 1 and res["dry_run"] is dry


def test_enqueue_dry_run_and_fresh_preview_split_across_lanes(candidate):
    c1 = _add_job("https://careers.example.com/jobs/11", source="career")
    c2 = _add_job("https://careers.example.com/jobs/12", source="career")
    res = selected_apply.enqueue(candidate, [c1, c2], True, fresh_preview=True)

    assert [s["args"]["lane"] for s in candidate["_spawned"]] == ["career-1", "career-2"]
    for s in candidate["_spawned"]:
        params = json.loads(s["argv"][2])
        assert params["fresh_preview"] is True
        assert params["lane"] == s["args"]["lane"]
    assert len(res["lanes"]) == 2


def test_enqueue_partial_spawn_failure_keeps_started_lanes_and_restores_failed_jobs(candidate, monkeypatch):
    c1 = _add_job("https://careers.example.com/jobs/21", source="career")
    c2 = _add_job("https://careers.example.com/jobs/22", source="career")
    l1 = _add_job("https://www.linkedin.com/jobs/view/601", source="linkedin")

    calls = []

    def flaky_spawn(kind, argv, cwd, env, dry_run, args):
        calls.append(args["lane"])
        if args["lane"] == "career-1":
            raise RuntimeError("spawn failed for career-1")
        return {"run_id": f"ok-{args['lane']}", "dry_run": dry_run}

    monkeypatch.setattr(core, "spawn", flaky_spawn)
    res = selected_apply.enqueue(candidate, [c1, c2, l1], False)

    assert calls == ["board", "career-1", "career-2"]
    assert res["run_ids"] == ["ok-board", "ok-career-2"]
    assert [l["lane"] for l in res["lanes"]] == ["board", "career-2"]
    assert res["jobs"] == 2
    assert res["run_id"] == "ok-board"

    with core.db() as db:
        statuses = {r["id"]: r["status"] for r in db.execute("SELECT id,status FROM jobs")}
        tasks_by_job = {r["job_id"]: dict(r) for r in db.execute("SELECT * FROM application_tasks")}
    assert statuses[c1] == "scored"
    assert statuses[l1] == "queued"
    assert statuses[c2] == "queued"
    assert tasks_by_job[c1]["state"] == "failed"
    assert tasks_by_job[l1]["state"] == "queued"
    assert tasks_by_job[c2]["state"] == "queued"


def test_enqueue_all_spawns_failing_reraises_and_restores_all(candidate, monkeypatch):
    c1 = _add_job("https://careers.example.com/jobs/31", source="career")
    l1 = _add_job("https://www.linkedin.com/jobs/view/701", source="linkedin")

    def always_fail(*a, **kw):
        raise RuntimeError("all spawns down")

    monkeypatch.setattr(core, "spawn", always_fail)
    with pytest.raises(RuntimeError, match="all spawns down"):
        selected_apply.enqueue(candidate, [c1, l1], False)

    with core.db() as db:
        statuses = {r["id"]: r["status"] for r in db.execute("SELECT id,status FROM jobs")}
        task_states = [r["state"] for r in db.execute("SELECT state FROM application_tasks")]
    assert statuses == {c1: "scored", l1: "scored"}
    assert task_states == ["failed", "failed"]


# ---------------------------------------------------------------- d. executor profile dir
@pytest.mark.parametrize("method,lane,expected_leaf", [
    ("career", "career-2", "career-2"),
    ("career", "career-1", "career"),
    ("career", "", "career"),
    ("linkedin", "board", "linkedin"),
    ("naukri", "board", "naukri"),
])
def test_executor_profile_dir_helper(tmp_path, monkeypatch, method, lane, expected_leaf):
    monkeypatch.setattr(core, "ROOT", tmp_path)
    assert selected_apply.executor_profile_dir(method, lane) == tmp_path / ".profiles" / expected_leaf


def test_browser_executor_uses_separate_profile_dir_for_career_2(candidate, tmp_path, monkeypatch):
    import ats_preflight
    import attention
    import browser_runtime
    import composer
    import form_qa

    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(ats_preflight, "check", lambda url: {"state": "ok"})
    monkeypatch.setattr(attention, "available", lambda *a: False)
    monkeypatch.setattr(browser_runtime, "executable", lambda *a: "fixture-browser")
    monkeypatch.setattr(composer, "resume_text", lambda path: "")
    monkeypatch.setattr(career_apply, "facts", lambda *a: {})
    monkeypatch.setattr(form_qa, "answers", lambda **kw: {})
    monkeypatch.setattr(career_apply, "tailored_cover", lambda *a: "")
    monkeypatch.setattr(career_apply, "make_asker", lambda *a: None)
    monkeypatch.setattr(career_apply, "apply_one", lambda *a, **kw: {"status": "dry_filled", "submission_attempted": False})

    launched_dirs = []
    fake_ctx = SimpleNamespace(
        set_default_timeout=lambda *a: None,
        set_default_navigation_timeout=lambda *a: None,
        close=lambda: None,
    )

    def fake_launch(user_data_dir, **kwargs):
        launched_dirs.append(user_data_dir)
        return fake_ctx

    for lane, expected_leaf in (("career-1", "career"), ("career-2", "career-2")):
        ex = selected_apply.BrowserExecutor(candidate, lane=lane)
        ex.playwright = SimpleNamespace(chromium=SimpleNamespace(launch_persistent_context=fake_launch))
        res = ex({"id": 1, "url": "https://careers.example.com/jobs/1"}, "career", True)
        assert res["status"] == "dry_filled"
        assert (tmp_path / ".profiles" / expected_leaf).is_dir()

    assert launched_dirs == [
        str(tmp_path / ".profiles" / "career"),
        str(tmp_path / ".profiles" / "career-2"),
    ]


# ---------------------------------------------------------------- e. concurrent caps
@pytest.mark.parametrize("second_kind", ["career", "linkedin"])
def test_concurrent_lanes_enforce_daily_total_cap(candidate, monkeypatch, second_kind):
    candidate["limits"]["max_applies_per_day_total"] = 5
    _add_applied_today(4)  # R9b L1: the live cap check reads the applications table in the same statement
    monkeypatch.setattr(career_apply, "record", lambda *a, **kw: None)

    j1 = _add_job("https://careers.example.com/jobs/81", source="career")
    j2_url = ("https://careers.example.com/jobs/82" if second_kind == "career"
              else "https://www.linkedin.com/jobs/view/802")
    j2 = _add_job(j2_url, source=second_kind)
    # Two lanes enqueued separately while 4 of 5 daily slots are used.
    q1 = selected_apply.enqueue(candidate, [j1], False)
    q2 = selected_apply.enqueue(candidate, [j2], False)
    t1, t2 = q1["task_id"], q2["task_id"]

    # Synchronize both lanes so they try to start their live job at the exact same moment.
    barrier = threading.Barrier(2)
    real_allowed = core.real_actions_allowed

    def synced_allowed(p):
        barrier.wait(timeout=5)
        return real_allowed(p)

    monkeypatch.setattr(core, "real_actions_allowed", synced_allowed)

    def slow_execute(job, method, dry):
        import time
        time.sleep(0.08)
        return {"status": "applied", "submission_attempted": True, "submission_confirmed": True, "filled": 1}

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(selected_apply.run, t1, profile=candidate, execute=slow_execute,
                         emit=lambda *a, **kw: None, session_ok=lambda *a: True)
        f2 = pool.submit(selected_apply.run, t2, profile=candidate, execute=slow_execute,
                         emit=lambda *a, **kw: None, session_ok=lambda *a: True)
        r1, r2 = f1.result(timeout=10), f2.result(timeout=10)

    assert r1["applied"] + r2["applied"] == 1
    assert r1["cancelled"] + r2["cancelled"] == 1
    cancelled_res = r1 if r1["cancelled"] == 1 else r2
    assert cancelled_res["results"][0]["reason"] == "The daily application cap has been reached."


def test_concurrent_split_career_lanes_enforce_daily_total_cap(candidate, monkeypatch):
    candidate["limits"]["max_applies_per_day_total"] = 5
    applied = 0
    monkeypatch.setattr(core, "applied_today", lambda: applied)
    monkeypatch.setattr(career_apply, "record", lambda *a, **kw: None)

    j1 = _add_job("https://careers.example.com/jobs/83", source="career")
    j2 = _add_job("https://careers.example.com/jobs/84", source="career")
    queued = selected_apply.enqueue(candidate, [j1, j2], False)
    assert [l["lane"] for l in queued["lanes"]] == ["career-1", "career-2"]
    t1, t2 = queued["lanes"][0]["task_id"], queued["lanes"][1]["task_id"]

    applied = 4
    _add_applied_today(4)  # R9b L1: the live cap check reads the applications table itself
    barrier = threading.Barrier(2)
    real_allowed = core.real_actions_allowed

    def synced_allowed(p):
        barrier.wait(timeout=5)
        return real_allowed(p)

    monkeypatch.setattr(core, "real_actions_allowed", synced_allowed)

    def slow_execute(job, method, dry):
        import time
        time.sleep(0.08)
        return {"status": "applied", "submission_attempted": True, "submission_confirmed": True, "filled": 1}

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(selected_apply.run, t1, profile=candidate, execute=slow_execute,
                         emit=lambda *a, **kw: None, session_ok=lambda *a: True)
        f2 = pool.submit(selected_apply.run, t2, profile=candidate, execute=slow_execute,
                         emit=lambda *a, **kw: None, session_ok=lambda *a: True)
        r1, r2 = f1.result(timeout=10), f2.result(timeout=10)

    assert r1["applied"] + r2["applied"] == 1
    assert r1["cancelled"] + r2["cancelled"] == 1
    cancelled_res = r1 if r1["cancelled"] == 1 else r2
    assert cancelled_res["results"][0]["reason"] == "The daily application cap has been reached."


def test_concurrent_career_lanes_enforce_daily_career_cap(candidate, monkeypatch):
    candidate["limits"]["max_applies_per_day_total"] = 20
    candidate["autopilot"]["career_apply_max_per_day"] = 5
    monkeypatch.setattr(career_apply, "record", lambda *a, **kw: None)

    with core.db() as db:
        for i in range(4):
            db.execute(
                "INSERT INTO applications(platform,title,company,location,url,status,at) VALUES('career','Eng','Co','IN',?,'applied',?)",
                (f"https://careers.example.com/past/{i}", core.now_iso()),
            )

    j1 = _add_job("https://careers.example.com/jobs/91", source="career")
    j2 = _add_job("https://careers.example.com/jobs/92", source="career")
    queued = selected_apply.enqueue(candidate, [j1, j2], False)
    assert [l["lane"] for l in queued["lanes"]] == ["career-1", "career-2"]
    t1, t2 = queued["lanes"][0]["task_id"], queued["lanes"][1]["task_id"]

    barrier = threading.Barrier(2)
    real_allowed = core.real_actions_allowed

    def synced_allowed(p):
        barrier.wait(timeout=5)
        return real_allowed(p)

    monkeypatch.setattr(core, "real_actions_allowed", synced_allowed)

    def slow_execute(job, method, dry):
        import time
        time.sleep(0.08)
        return {"status": "applied", "submission_attempted": True, "submission_confirmed": True, "filled": 1}

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(selected_apply.run, t1, profile=candidate, execute=slow_execute,
                         emit=lambda *a, **kw: None, session_ok=lambda *a: True)
        f2 = pool.submit(selected_apply.run, t2, profile=candidate, execute=slow_execute,
                         emit=lambda *a, **kw: None, session_ok=lambda *a: True)
        r1, r2 = f1.result(timeout=10), f2.result(timeout=10)

    assert r1["applied"] + r2["applied"] == 1
    assert r1["cancelled"] + r2["cancelled"] == 1
    cancelled_res = r1 if r1["cancelled"] == 1 else r2
    assert cancelled_res["results"][0]["reason"] == "Career application cap reached."


def test_concurrent_fallback_career_cap_enforces_single_winner(candidate, monkeypatch):
    import career_resolve
    candidate["limits"]["max_applies_per_day_total"] = 20
    candidate["autopilot"]["career_apply_max_per_day"] = 5
    monkeypatch.setattr(career_apply, "record", lambda *a, **kw: None)
    monkeypatch.setattr(career_resolve, "verify_explicit_route", lambda job, url: url)

    with core.db() as db:
        for i in range(4):
            db.execute(
                "INSERT INTO applications(platform,title,company,location,url,status,at) VALUES('career','Eng','Co','IN',?,'applied',?)",
                (f"https://careers.example.com/fallback-past/{i}", core.now_iso()),
            )

    j_board = _add_job("https://www.linkedin.com/jobs/view/991", source="linkedin")
    j_career = _add_job("https://careers.example.com/jobs/992", source="career")
    q_board = selected_apply.enqueue(candidate, [j_board], False)
    q_career = selected_apply.enqueue(candidate, [j_career], False)
    t_board, t_career = q_board["task_id"], q_career["task_id"]

    board_in_linkedin = threading.Event()
    career_entered_emit = threading.Event()

    def execute(job, method, dry):
        if method == "linkedin":
            board_in_linkedin.set()
            career_entered_emit.wait(timeout=5)
            return {
                "status": "no_form",
                "reason_code": "external_route",
                "external_evidence": "explicit_apply_link",
                "external_url": "https://careers.example.com/jobs/991-ext",
                "submission_attempted": False,
                "submission_confirmed": False,
                "filled": 0,
            }
        import time
        time.sleep(0.05)
        return {"status": "applied", "submission_attempted": True, "submission_confirmed": True, "filled": 1}

    def career_emit(*a, **k):
        career_entered_emit.set()
        board_in_linkedin.wait(timeout=5)

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_board = pool.submit(selected_apply.run, t_board, profile=candidate, execute=execute,
                              emit=lambda *a, **k: None, session_ok=lambda *a: True)
        f_career = pool.submit(selected_apply.run, t_career, profile=candidate, execute=execute,
                               emit=career_emit, session_ok=lambda *a: True)
        r_board, r_career = f_board.result(timeout=10), f_career.result(timeout=10)

    assert r_board["applied"] + r_career["applied"] == 1
    assert r_board["cancelled"] + r_career["cancelled"] <= 1


def test_two_claims_before_cap_check_still_lets_exactly_one_proceed(candidate, monkeypatch):
    candidate["limits"]["max_applies_per_day_total"] = 5
    applied = 0
    monkeypatch.setattr(core, "applied_today", lambda: applied)
    monkeypatch.setattr(career_apply, "record", lambda *a, **kw: None)

    j1 = _add_job("https://careers.example.com/jobs/993", source="career")
    j2 = _add_job("https://careers.example.com/jobs/994", source="career")
    queued = selected_apply.enqueue(candidate, [j1, j2], False)
    t1, t2 = queued["lanes"][0]["task_id"], queued["lanes"][1]["task_id"]
    applied = 4
    _add_applied_today(4)  # R9b L1: the live cap check reads the applications table itself

    barrier = threading.Barrier(2)
    real_allowed = core.real_actions_allowed
    running_at_barrier = []

    def synced_allowed(p):
        barrier.wait(timeout=5)
        with core.db() as db:
            running_at_barrier.append(
                db.execute("SELECT COUNT(*) FROM application_tasks WHERE state='running'").fetchone()[0]
            )
        barrier.wait(timeout=5)
        return real_allowed(p)

    monkeypatch.setattr(core, "real_actions_allowed", synced_allowed)

    def slow_execute(job, method, dry):
        import time
        time.sleep(0.05)
        return {"status": "applied", "submission_attempted": True, "submission_confirmed": True, "filled": 1}

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(selected_apply.run, t1, profile=candidate, execute=slow_execute,
                         emit=lambda *a, **k: None, session_ok=lambda *a: True)
        f2 = pool.submit(selected_apply.run, t2, profile=candidate, execute=slow_execute,
                         emit=lambda *a, **k: None, session_ok=lambda *a: True)
        r1, r2 = f1.result(timeout=10), f2.result(timeout=10)

    assert running_at_barrier == [2, 2]
    assert r1["applied"] + r2["applied"] == 1
    assert r1["cancelled"] + r2["cancelled"] == 1
