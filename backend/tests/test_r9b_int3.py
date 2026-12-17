"""Round 9b fix round 3, integration: what the five fix branches left between them.

- N16 (second half) at the legacy dispatcher: applied, uncertain and running live slots are read in ONE statement.
- N9 wiring: when a run ends, or its process is found dead, its waiting app requests expire (no answer is kept).
- N19 in apply_jobs: a run refused at dispatch is not described as a live run.
- N4 + N16 in the LinkedIn bot: the bot counts today's slots exactly as the hub does.
Synthetic data and processes only; no browser, no job site, no network."""
import pytest

import attention
import core
import launcher
import selected_apply
import server
from test_r9_notify import P
from test_r9b_dispatch_fixes import legacy_env  # noqa: F401 - pytest fixture
from test_r9b_legacy3 import (_add_application, _add_task, _queue_row, _stop_file, _submits, bot,  # noqa: F401
                              dispatch_env)

REAL_APPLIED_TODAY = core.applied_today


# ---------------------------------------------------------------- N16: one read at the legacy dispatcher
def test_legacy_dispatch_counts_a_confirmation_between_its_reads_once(dispatch_env, monkeypatch):
    prof, launched = dispatch_env
    prof["limits"]["max_applies_per_day_total"] = 2
    url = "https://careers.example.invalid/601"
    _add_application(url, status="unconfirmed")

    def read_then_confirm():
        n = REAL_APPLIED_TODAY()
        with core.db() as c:  # the employer's email confirms the attempt right after the applied count was read
            c.execute("UPDATE applications SET status='applied' WHERE url=?", (url,))
        return n

    monkeypatch.setattr(core, "applied_today", read_then_confirm)
    _queue_row("q-race", "apply-linkedin", {"JOBHUB_DAILY_CAP": "2"})
    assert core.dispatch_queue() == ["q-race"]
    assert launched[0][1]["JOBHUB_APPLY_REMAINING"] == "1"  # one application today, cap two: one slot is left


# ---------------------------------------------------------------- N9: a finished or dead run's requests expire
@pytest.fixture
def no_push(monkeypatch):
    monkeypatch.delenv("JOBHUB_API_TOKEN", raising=False)  # requests are stored only; nothing is sent


def test_launcher_end_expires_the_runs_waiting_requests(no_push, monkeypatch):
    monkeypatch.setenv("JOBHUB_RUN_ID", "run-ended-1")
    mine = attention.request("otp", "Workday", "https://x.example.test/otp", "Enter code", profile=P, run_id="run-ended-1")
    other = attention.request("otp", "Workday", "https://x.example.test/otp", "Enter code", profile=P, run_id="run-other")
    unbound = attention.request("login", "LinkedIn", "https://www.linkedin.com/login", "Session expired", profile=P)
    monkeypatch.setattr(selected_apply, "reconcile", lambda *a, **k: None)
    launcher._release_application_tasks()
    assert attention.get(mine)["status"] == "expired"
    assert attention.answer(mine, "123456") is False
    assert attention.get(other)["status"] == "open"
    assert attention.get(unbound)["status"] == "open"  # a session_check login link is not bound to a waiting run


def test_a_dead_run_found_at_reconcile_expires_its_waiting_requests(no_push, monkeypatch):
    with core.db() as c:
        c.execute("INSERT INTO runs VALUES(?,?,?,?,?,?,?)",
                  ("run-dead-1", "applications-selected", "{}", core.now_iso(), str(core.RUNS / "run-dead-1.log"), 999999, 0))
    rid = attention.request("question", "Acme", "https://x.example.test/q", "Expected CTC?", profile=P, run_id="run-dead-1")
    monkeypatch.setattr(core, "_alive", lambda pid, log_path="": False)
    assert core.reconcile_stale_runs() == ["run-dead-1"]
    assert attention.get(rid)["status"] == "expired"


# ---------------------------------------------------------------- N19: apply_jobs does not call a refused run live
def test_apply_jobs_does_not_describe_a_refused_run_as_live(legacy_env, monkeypatch):
    reason = "The daily application cap was reached before this run started; nothing was sent."
    monkeypatch.setattr(core, "spawn", lambda *a, **k: {"run_id": "r-refused", "pid": 0, "log": "", "dry_run": False,
                                                         "not_started": True, "state": "refused", "reason": reason})
    res = server.apply_jobs({"platform": "linkedin", "dry_run": False, "limit": 1})
    assert res["not_started"] is True
    assert "LIVE" not in res["note"] and "nothing was sent" in res["note"], res["note"]


# ---------------------------------------------------------------- N4 + N16: the bot counts like the hub
def test_bot_counts_a_reviewed_live_submission_like_the_hub(bot):
    url = "https://careers.example.invalid/n4"
    _add_application(url, status="already_applied")  # the user reviewed an uncertain live attempt as applied
    _add_task(90, url, state="already_applied", result={"status": "already_applied", "reviewed_by": "user"})
    with core.db() as c:
        assert selected_apply._cap_usage(c)[0] == 1  # the hub holds today's slot for it
    assert _submits(bot, "Engineer @ Alpha") == 0  # cap one: the bot must not send a second application
