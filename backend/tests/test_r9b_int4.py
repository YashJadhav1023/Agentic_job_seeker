"""Round 9b fix round 4, integration: six small gaps found by independent review.

- F1: dead runs finalized by run_status or cancel_run expire their waiting app requests.
- F2: malformed queued rows fail alone during dispatch without blocking valid rows.
- F5a: server.apply_jobs counts today's used slots in one statement via selected_apply._used_today.
- F5b: linkedin_bot stops cleanly without SystemExit once JOBHUB_APPLY_REMAINING is reached.
- F6a: server_apply.career_apply and autopilot_run surface not_started reason instead of LIVE note.
- F8: career_apply_browser.apply_one's hand_over never calls human once STOP is on.
Synthetic data, fake drivers and fake processes only; no live server, no job site, no network."""
import json
from pathlib import Path

import pytest

import attention
import career_apply as ca
import career_apply_browser as cb
import core
import server
import server_apply
from test_r9_browser import F, _run, browser  # noqa: F401 - pytest fixtures
from test_r9_notify import P
from test_r9b_dispatch_fixes import legacy_env  # noqa: F401 - pytest fixture
from test_r9b_legacy3 import _add_application, _queue_row, _stop_file, bot, dispatch_env  # noqa: F401

REAL_APPLIED_TODAY = core.applied_today


# ---------------------------------------------------------------- F1: dead runs expire app requests on any finalization
@pytest.fixture
def no_push(monkeypatch):
    monkeypatch.delenv("JOBHUB_API_TOKEN", raising=False)


def _insert_dead_run(rid: str):
    with core.db() as c:
        c.execute("INSERT INTO runs VALUES(?,?,?,?,?,?,?)",
                  (rid, "applications-selected", "{}", core.now_iso(), str(core.RUNS / f"{rid}.log"), 999999, 0))


def test_f1_run_status_of_dead_run_expires_waiting_requests(no_push, monkeypatch):
    _insert_dead_run("run-dead-status")
    mine = attention.request("question", "Acme", "https://x.example.test/q", "Notice period?", profile=P,
                             run_id="run-dead-status")
    other = attention.request("question", "Acme", "https://x.example.test/q2", "Expected CTC?", profile=P,
                              run_id="run-other")
    monkeypatch.setattr(core, "_alive", lambda pid, log_path="": False)

    st = core.run_status("run-dead-status", 0)
    assert st["running"] is False and st["exit_code"] == 137
    assert attention.get(mine)["status"] == "expired"
    assert attention.answer(mine, "30") is False
    assert attention.get(other)["status"] == "open"


def test_f1_cancel_run_of_dead_run_expires_waiting_requests(no_push, monkeypatch):
    _insert_dead_run("run-dead-cancel")
    mine = attention.request("otp", "Workday", "https://x.example.test/otp", "Enter code", profile=P,
                             run_id="run-dead-cancel")
    other = attention.request("otp", "Workday", "https://x.example.test/otp2", "Enter code", profile=P,
                              run_id="run-other")
    monkeypatch.setattr(core, "_alive", lambda pid, log_path="": False)

    res = core.cancel_run("run-dead-cancel")
    assert res["cancelled"] is True
    assert attention.get(mine)["status"] == "expired"
    assert attention.answer(mine, "123456") is False
    assert attention.get(other)["status"] == "open"


# ---------------------------------------------------------------- F2: malformed queued row fails alone
def test_f2_malformed_queued_rows_fail_alone_and_valid_row_launches(dispatch_env, monkeypatch):
    _, launched = dispatch_env
    monkeypatch.setattr(core, "running_runs", lambda: [])
    with core.db() as c:
        c.execute("INSERT INTO run_queue(id,kind,argv,cwd,env,dry_run,args,parent,queued_at) VALUES(?,?,?,?,?,?,?,?,?)",
                  ("q-bad-env", "childwork", json.dumps(["py"]), ".", "[]", 1, "{}", "", core.now_iso()))
        c.execute("INSERT INTO run_queue(id,kind,argv,cwd,env,dry_run,args,parent,queued_at) VALUES(?,?,?,?,?,?,?,?,?)",
                  ("q-bad-argv", "childwork", "not json", ".", "{}", 1, "{}", "", core.now_iso()))
    _queue_row("q-valid", "childwork", {}, dry=1)

    assert core.dispatch_queue() == ["q-valid"]
    assert [rid for rid, _ in launched] == ["q-valid"]
    for bad in ("q-bad-env", "q-bad-argv"):
        st = core.run_status(bad, 5)
        assert st["running"] is False
        assert st["exit_code"] not in (None, 0)
        assert core.queue_position(bad) == 0


# ---------------------------------------------------------------- F5a: apply_jobs reads used slots in one statement
def test_f5a_apply_jobs_counts_a_confirmation_between_reads_once(legacy_env, monkeypatch):
    prof = legacy_env
    prof["limits"]["max_applies_per_day_total"] = 2
    url = "https://careers.example.invalid/f5a"
    _add_application(url, status="unconfirmed")

    def read_then_confirm():
        n = REAL_APPLIED_TODAY()
        with core.db() as c:
            c.execute("UPDATE applications SET status='applied' WHERE url=?", (url,))
        return n

    monkeypatch.setattr(core, "applied_today", read_then_confirm)
    calls = []
    monkeypatch.setattr(core, "spawn",
                        lambda kind, argv, cwd, env, dry, args: calls.append(args) or {"run_id": "r-f5a"})
    server.apply_jobs({"platform": "linkedin", "dry_run": False, "limit": 5})
    assert calls[0]["limit"] == 1


# ---------------------------------------------------------------- F5b: legacy bot ends cleanly on allowance
def test_f5b_bot_stops_cleanly_when_allowance_is_used_up(bot, monkeypatch):
    monkeypatch.setenv("JOBHUB_APPLY_REMAINING", "1")
    bot.config.SEARCH["keywords"] = ["engineer", "devops"]

    class Card:
        pass

    class Drv:
        def execute_script(self, *a):
            return None

        def find_elements(self, *a):
            return [Card(), Card()]

        def quit(self):
            pass

    apply_calls = []
    search_calls = []

    def fake_apply(driver, card, titles):
        apply_calls.append(card)
        bot._SUBMITTED += 1
        return True

    monkeypatch.setattr(bot, "get_driver", lambda: Drv())
    monkeypatch.setattr(bot, "linkedin_login", lambda d: True)
    monkeypatch.setattr(bot, "search_jobs", lambda d, k, **kw: search_calls.append(k))
    monkeypatch.setattr(bot, "get_job_cards", lambda d: [Card(), Card()])
    monkeypatch.setattr(bot, "apply_to_job", fake_apply)
    monkeypatch.setattr(bot, "save_log", lambda titles: None)

    bot.run_linkedin_bot()
    assert len(apply_calls) == 1
    assert len(search_calls) == 1
    assert bot._HALT == ""


# ---------------------------------------------------------------- F6a: not_started note in server_apply
@pytest.mark.parametrize("handler,args", [
    (server_apply.career_apply, {"dry_run": False}),
    (server_apply.autopilot_run, {"dry_run": False}),
])
def test_f6a_live_handlers_do_not_call_not_started_run_live(legacy_env, monkeypatch, handler, args):
    reason = "Applications were paused before this run started; nothing was sent."
    monkeypatch.setattr(core, "spawn", lambda *a, **k: {
        "run_id": "r1", "pid": 0, "log": "", "dry_run": False,
        "not_started": True, "state": "cancelled", "reason": reason,
    })
    res = handler(dict(args))
    assert res["not_started"] is True
    assert "LIVE" not in res["note"] and "nothing was sent" in res["note"], res["note"]


# ---------------------------------------------------------------- F8: hand_over skips human under STOP
def test_f8_hand_over_never_calls_human_once_stop_is_on(browser, F, tmp_path, monkeypatch):
    (tmp_path / "data").mkdir(exist_ok=True)
    monkeypatch.setattr(cb, "ROOT", tmp_path)
    monkeypatch.setattr(ca, "ROOT", tmp_path)
    monkeypatch.setattr(cb, "STEP_WAIT_MS", 1200)
    monkeypatch.setattr(cb, "CONFIRMATION_WAIT_MS", 1200)

    spy_calls = []

    def account_then_stop(page):
        (tmp_path / "data" / "STOP").write_text("1")
        return "failed"

    def spy(page, kind, reason):
        spy_calls.append((kind, reason))
        return True

    login_html = ('<!doctype html><html><body><h1>Backend Engineer</h1>'
                  '<p>Sign in to apply</p><input type="password" id="pw">'
                  '<button type="button">Sign in</button></body></html>')
    res, _, _ = _run(browser, F, tmp_path, login_html, account=account_then_stop, human=spy)
    assert res["status"] == "login"
    assert spy_calls == []
