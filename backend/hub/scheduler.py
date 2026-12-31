"""Built-in scheduler, 24/7 inside the API process. Two kinds of timers:

ALARMS (like a phone alarm): at a clock time on chosen days, run a list of tasks one after another - find HR emails,
send emails, bulk email, LinkedIn apply, Naukri apply, post scan, global search, full autopilot. Every task becomes a
normal background run, so when several start together at most 3 execute and the rest wait in the run queue.
Manage them with alarm_set / alarm_list / alarm_delete / alarm_run_now (or the Schedule screen in the app).

INTERVALS: runs the autopilot and/or the hiring-post scan every N hours.

Off by default. Turn on in the profile:
  autopilot:  schedule_every_hours: 3      # 0 = off
  post_scan:  schedule_every_hours: 2      # 0 = off
A tick is skipped when the kill-switch (data/STOP) is on or a run that shares the same browser profile is still
running. Each run uses the profile's normal safety settings (dry-run unless the profile allows live actions).
Disable the thread entirely with JOBHUB_SCHEDULER=0; queued runs are then still started by core's queue dispatcher.
"""
from __future__ import annotations

import json
import os
import threading
import uuid
import time
from contextvars import ContextVar
from datetime import datetime, timedelta

import core

TICK_SEC = 60
QUEUE_TICK_SEC = 5
APPLY_CONFIRM_HOURS = 0.5
HEARTBEAT_MAX_AGE_SEC = 600
BACKUP_TIME = (3, 30)
JOBS = {"autopilot": ("autopilot", "autopilot_run"), "posts": ("post_scan", "scan_hiring_posts")}
_thread = None
_queue_thread = None
_tick_heartbeat: float | None = None
_queue_heartbeat: float | None = None
_started_at: float | None = None
_watchdog_restarted: set[str] = set()
run_origin = ContextVar("run_origin", default="manual")


def _invoke(origin, handler, args):
    token = run_origin.set(origin)
    try:
        return handler(args)
    finally:
        run_origin.reset(token)


def _due(key: str, hours: float, now: datetime) -> bool:
    last = core.kv_get(f"scheduler:{key}:last")
    if not last or now - datetime.fromisoformat(last) >= timedelta(hours=hours):
        return True
    return datetime.fromisoformat(last) - now > timedelta(hours=1)  # the clock was corrected backwards


def beat() -> None:
    """The timer thread is at work: a long timer (the first reading of a full inbox) is not a dead scheduler."""
    global _tick_heartbeat
    if threading.current_thread() is _thread:
        _tick_heartbeat = time.monotonic()


def _isolated(name: str, fn, now: datetime, out: dict) -> None:
    """Run one timer. Its failure is kept, tried again after a growing pause (at most an hour) and told to the owner once
    when it keeps failing; it never stops the timers behind it."""
    import services
    beat()
    try:
        retry = core.kv_get(f"scheduler:{name}:retry") or {}
        if retry and now < datetime.fromisoformat(retry["at"]) and now >= datetime.fromisoformat(retry["failed"]):
            return
        fn()
        if retry:
            core.kv_set(f"scheduler:{name}:retry", {})
            services.up(f"timer {name}")
    except Exception as e:  # noqa: BLE001
        print(f"scheduler timer {name} failed: {type(e).__name__}: {e}", flush=True)
        out[name] = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:160]}"}
        try:
            n = int((core.kv_get(f"scheduler:{name}:retry") or {}).get("n") or 0) + 1
            core.kv_set(f"scheduler:{name}:retry", {"n": n, "failed": now.isoformat(), "at": (now + timedelta(minutes=min(60, 2 ** n))).isoformat()})
            services.down(f"timer {name}", f"The {name.replace('_', ' ')} timer keeps failing ({type(e).__name__}).", after=3)
        except Exception:  # noqa: BLE001 - the database itself is the problem; the next tick tries again
            pass


def _selected(p: dict, out: dict) -> None:
    """Jobs the owner selected whose run died go on, in the owner's order"""
    import selected_apply
    if done := selected_apply.continue_selected(p):
        out["selected_jobs"] = done


def _retention(now: datetime, out: dict) -> None:
    if _due("retention", 24, now):
        import retention
        core.kv_set("scheduler:retention:last", now.isoformat())
        if done := retention.daily():
            out["retention"] = done


def _disk(p: dict, now: datetime) -> None:
    if _due("disk", 1, now):
        import resume
        import services
        services.check_disk(p)
        resume.tell_damage(p)
        core.kv_set("scheduler:disk:last", now.isoformat())


def tick(now: datetime | None = None) -> dict:
    """One scheduler pass. Returns {job: result} for jobs that were due. Safe to call from tests."""
    now = now or datetime.now()
    out = {}
    if _backup_at(now) <= now <= _backup_at(now) + timedelta(minutes=CATCH_UP_MIN):  # not called at other times: nothing to do is no success
        _isolated("backup", lambda: _backup(now, out), now, out)  # first, and without the profile: it protects all the rest
    p, damage = _profile()
    if not damage:  # what starts a run waits for a readable profile: it says what may be sent
        _isolated("alarms", lambda: _alarms(now, out), now, out)
    _isolated("disk", lambda: _disk(p, now), now, out)
    for key in JOBS if not damage else ():
        _isolated(key, lambda key=key: _interval(key, p, now, out), now, out)
    _isolated("inbox_scan", lambda: _inbox(p, now, out), now, out)
    _isolated("apply_confirm", lambda: _confirm(p, now, out), now, out)
    if not damage:
        _isolated("selected_jobs", lambda: _selected(p, out), now, out)
    _isolated("retention", lambda: _retention(now, out), now, out)
    if not damage:
        _isolated("sign_in_check", lambda: _sign_ins(out), now, out)
    _isolated("alerts", lambda: _alerts(p), now, out)
    return out


_good_profile: dict | None = None


def _profile() -> tuple[dict, str]:
    """-> (profile, what is wrong with the file). A damaged file is told once; the timers that only read, and the alert itself, go
    on with the last good copy: the one of this process, else the newest backup."""
    global _good_profile
    import services
    try:
        p = core.load_profile()
        if not isinstance(p, dict):
            raise ValueError("it is empty")
    except Exception as e:  # noqa: BLE001 - a broken profile must not kill the thread
        p = _good_profile
        if p is None:
            import yaml
            for old in sorted((core.DB_PATH.parent / "backups").glob("profile-*.yaml"), reverse=True):
                try:
                    p = yaml.safe_load(old.read_text(encoding="utf-8"))
                except Exception:  # noqa: BLE001 - an older one may be readable
                    continue
                if isinstance(p, dict):
                    break
        p = p if isinstance(p, dict) else {}
        services.down("Your profile file", f"The profile on the server can not be read ({type(e).__name__}). Searches, alarms and "
                      "applications wait until it is repaired or restored from a backup.", p, after=2)
        return p, type(e).__name__
    _good_profile = p
    services.up("Your profile file")
    return p, ""


def _alerts(p: dict) -> None:
    import alerts
    import unsure
    try:
        unsure.settle()
    finally:  # one message that can not be settled holds back no alert; its error still reaches _isolated
        alerts.deliver(p)


def _alarms(now: datetime, out: dict) -> None:
    import autopilot
    for al in due_alarms(now):
        core.kv_set(f"alarm:{al['id']}:last", _planned(al, now))  # once per planned time, even if a task fails
        if autopilot.stopped():
            out["alarm:" + al["id"]] = {"skipped": "kill-switch on"}
            continue
        res = run_alarm(al)
        core.kv_set(f"alarm:{al['id']}:result", {"at": now.isoformat(timespec="seconds"), "runs": res})
        out["alarm:" + al["id"]] = res


def _interval(key: str, p: dict, now: datetime, out: dict) -> None:
    import autopilot
    import server
    section, tool = JOBS[key]
    hours = float((p.get(section) or {}).get("schedule_every_hours") or 0)
    if hours <= 0 or not _due(key, hours, now):
        return
    if autopilot.stopped():
        out[key] = {"skipped": "kill-switch on"}
        return
    res = _invoke("interval", server.HANDLERS[tool], {})
    if res.get("error") and "still running" in res["error"]:
        out[key] = {"skipped": res["error"]}
        return  # try again on the next tick
    core.kv_set(f"scheduler:{key}:last", now.isoformat(timespec="seconds"))
    core.kv_set(f"scheduler:{key}:result", {"at": now.isoformat(timespec="seconds"),
                                            "run_id": res.get("run_id"), "error": res.get("error")})
    out[key] = res


def _inbox(p: dict, now: datetime, out: dict) -> None:
    """Opt-outs, bounces and recruiter replies: every 30 minutes whenever Gmail is linked, also during STOP, because this only
    reads. inbox_scan.schedule_every_hours sets another pace; 0 there = off."""
    import mail_reader
    hours = (p.get("inbox_scan") or {}).get("schedule_every_hours")
    hours = float(hours or 0) if hours is not None else INBOX_HOURS if mail_reader.linked(p)[0] else 0
    if hours <= 0 or not _due("inbox_scan", hours, now):
        return
    try:
        import email_scanner
        import autopilot
        opted = autopilot.read_opt_outs(p)
        res = {**email_scanner.scan_inbox(p), **({"unsubscribes": opted["unsubscribes"]} if opted.get("unsubscribes") else {})}
        core.kv_set("scheduler:inbox_scan:last", now.isoformat(timespec="seconds"))
        core.kv_set("scheduler:inbox_scan:result", {"at": now.isoformat(timespec="seconds"), "result": res})
        out["inbox_scan"] = res
    except Exception as e:
        out["inbox_scan"] = {"error": str(e)}


def _confirm(p: dict, now: datetime, out: dict) -> None:
    """Confirm uncertain live applications from the employer's "thank you for applying" mail (read-only, every 30 min)"""
    if not _due("apply_confirm", APPLY_CONFIRM_HOURS, now):
        return
    core.kv_set("scheduler:apply_confirm:last", now.isoformat(timespec="seconds"))  # once per window, even on error
    try:
        import apply_confirm
        res = apply_confirm.reconcile(p)
    except Exception as e:  # noqa: BLE001 - mail trouble must not stop the scheduler
        res = {"error": type(e).__name__}
    core.kv_set("scheduler:apply_confirm:result", {"at": now.isoformat(timespec="seconds"), "result": res})
    if res.get("checked") or res.get("error"):
        out["apply_confirm"] = res


def _sign_ins(out: dict) -> None:
    """Look at a saved LinkedIn / Naukri / Indeed sign-in that no run used for most of a day (one browser at a time)"""
    try:
        import session_check
        checked = session_check.refresh_due()
        if checked:
            out["sign_in_check"] = checked
    except Exception as e:  # noqa: BLE001 - a sign-in check must not stop the scheduler
        out["sign_in_check"] = {"error": type(e).__name__}


def _backup_at(now: datetime) -> datetime:
    return now.replace(hour=BACKUP_TIME[0], minute=BACKUP_TIME[1], second=0, microsecond=0)


def _backup(now: datetime, out: dict) -> None:
    backup_at = _backup_at(now)
    if not (backup_at <= now <= backup_at + timedelta(minutes=CATCH_UP_MIN)
            and core.kv_get("scheduler:backup:last") != now.date().isoformat()):
        return
    try:
        import backup
        res = backup.make_backup()
        if not res.get("ok", True):
            raise RuntimeError(str(res.get("error") or res.get("integrity") or "the backup is not usable")[:160])
    except Exception as e:  # noqa: BLE001 - kept for the status screen, then _isolated tries again and tells the owner
        res = {"time": now.isoformat(timespec="seconds"), "ok": False, "size_bytes": 0,
               "integrity": "", "error": f"{type(e).__name__}: {e}"}
        try:
            core.kv_set("backup:last", res)
        except Exception:  # noqa: BLE001
            pass
        raise
    core.kv_set("scheduler:backup:last", now.date().isoformat())  # done for today; a failed one is tried again
    out["backup"] = res


# ---------------------------------------------------------------- alarms
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
TASKS = {
    "find_emails": "Find HR emails",
    "send_emails": "Send emails to matched jobs",
    "bulk_email": "Bulk email to HR contacts",
    "linkedin_apply": "LinkedIn Easy Apply",
    "naukri_apply": "Naukri apply",
    "scan_posts": "Scan LinkedIn hiring posts",
    "global_search": "Search all boards",
    "whatsapp_send": "WhatsApp messages with resume",
    "autopilot": "Full autopilot",
}
INBOX_HOURS = 0.5
CATCH_UP_MIN = 90   # a server that was down at the alarm time still runs it if it comes back within this window


def alarms() -> list:
    return core.kv_get("alarms", []) or []


def _save(items: list) -> None:
    core.kv_set("alarms", items)


def _clean(a: dict, existing: dict | None = None) -> dict:
    """Validate an alarm; raises ValueError with a message the app can show."""
    out = dict(existing or {})
    out.update({k: v for k, v in a.items() if k in ("id", "label", "time", "days", "tasks", "enabled", "dry_run", "bulk_limit",
                                                  "auto_apply")})
    t = str(out.get("time", "")).strip()
    try:
        hh, mm = t.split(":")
        assert 0 <= int(hh) <= 23 and 0 <= int(mm) <= 59
    except (ValueError, AssertionError):
        raise ValueError("time must be HH:MM (24 hour), e.g. 09:30") from None
    out["time"] = f"{int(hh):02d}:{int(mm):02d}"
    days = [str(d).lower()[:3] for d in (out.get("days") or [])]
    bad = [d for d in days if d not in DAYS]
    if bad:
        raise ValueError(f"unknown day(s) {bad}; use {DAYS}")
    out["days"] = [d for d in DAYS if d in days]           # empty = every day
    tasks = list(out.get("tasks") or [])
    if tasks == ["all"] or "all" in tasks:
        tasks = [t for t in TASKS if t not in ("global_search", "autopilot", "whatsapp_send")]   # WhatsApp is always opt-in
    bad = [t for t in tasks if t not in TASKS]
    if bad or not tasks:
        raise ValueError(f"tasks must be a non-empty subset of {list(TASKS)} (or ['all'])")
    out["tasks"] = list(dict.fromkeys(tasks))
    out["enabled"] = bool(out.get("enabled", True))
    out["label"] = str(out.get("label") or " + ".join(TASKS[t] for t in out["tasks"][:2]))[:60]
    if out.get("dry_run") is not None and type(out["dry_run"]) is not bool:
        raise ValueError("dry_run must be true, false or omitted")
    out["dry_run"] = out.get("dry_run")
    out["bulk_limit"] = max(1, min(int(out.get("bulk_limit") or 20), 100))
    out["auto_apply"] = bool(out.get("auto_apply", False))
    return out


def alarm_set(a: dict) -> dict:
    items = alarms()
    cur = next((x for x in items if x["id"] == a.get("id")), None) if a.get("id") else None
    if a.get("id") and not cur:
        return {"error": f"unknown alarm id {a['id']}"}
    try:
        al = _clean(a, cur)
    except ValueError as e:
        return {"error": str(e)}
    if not cur:
        al["id"] = "al-" + uuid.uuid4().hex[:6]
        items.append(al)
    else:
        items[items.index(cur)] = al
    now = datetime.now()
    if (day := _planned(al, now)) and day != now.date().isoformat() and (not cur or cur["time"] != al["time"]):
        core.kv_set(f"alarm:{al['id']}:last", day)  # set after midnight for the evening: not due for yesterday
    _save(items)
    return {"alarm": al, "next": next_fire(al)}


def alarm_delete(a: dict) -> dict:
    items = alarms()
    keep = [x for x in items if x["id"] != a["id"]]
    if len(keep) == len(items):
        return {"error": f"unknown alarm id {a['id']}"}
    _save(keep)
    return {"deleted": a["id"]}


def next_fire(al: dict, now: datetime | None = None) -> str | None:
    if not al.get("enabled"):
        return None
    now = now or datetime.now()
    hh, mm = (int(x) for x in al["time"].split(":"))
    for add in range(0, 8):
        d = (now + timedelta(days=add)).replace(hour=hh, minute=mm, second=0, microsecond=0)
        pending_today = (add == 0 and d <= now <= d + timedelta(minutes=CATCH_UP_MIN)
                         and core.kv_get(f"alarm:{al['id']}:last") != now.date().isoformat())
        if not (d > now or pending_today):
            continue
        if not al["days"] or DAYS[d.weekday()] in al["days"]:
            return d.isoformat(timespec="minutes")
    return None


def _task_call(task: str, al: dict, p: dict) -> tuple:
    """-> (tool name, args, via_toolrun). Safety stays with the tools: dry-run default, caps, live-action switch."""
    dry = {} if al.get("dry_run") is None else {"dry_run": al["dry_run"]}
    if task == "find_emails":
        loc_dict = (p.get("applicant") or {}).get("location") or {}
        locs = [l for l in (p.get("search") or {}).get("locations") or [] if str(l).strip().lower() not in ("", "all", "remote")]
        if locs:
            return "find_hr_emails", {"city": core.rotate("alarm_find_city", locs, 1)[0]}, False
        city = str(loc_dict.get("city") or "").strip()
        if city:
            return "find_hr_emails", {"city": city}, False
        country = str(loc_dict.get("country") or "").strip()
        if country:
            return "find_hr_emails", {"country": country}, False
        return "find_hr_emails", {}, False
    if task == "send_emails":
        return "autopilot_run", {"discover": False, "apply": False, "email": True, **dry}, False
    if task == "bulk_email":
        return "send_hr_emails", {"limit": al.get("bulk_limit", 20), **dry}, True
    if task == "linkedin_apply":
        return "apply_jobs", {"platform": "linkedin", **dry}, False
    if task == "naukri_apply":
        return "apply_jobs", {"platform": "naukri", **dry}, False
    if task == "scan_posts":
        return "scan_hiring_posts", {"auto_apply": al.get("auto_apply", False), **dry}, False
    if task == "whatsapp_send":
        return "whatsapp_send", {"limit": al.get("bulk_limit", 10), **({"dry_run": al["dry_run"]} if al.get("dry_run") is not None else {})}, False
    if task == "global_search":
        return "global_search", {"auto_apply": al.get("auto_apply", False), **dry}, False
    return "autopilot_run", dict(dry), False


def run_alarm(al: dict) -> list:
    """Start every task of an alarm. Each becomes a queued/running background run; returns what happened to each."""
    import server
    p = core.load_profile()
    out = []
    token = core.dedupe_active_spawn.set(True)
    try:
        for task in al["tasks"]:
            tool, args, via_run = _task_call(task, al, p)
            try:
                if via_run:
                    env = {"PYTHONUNBUFFERED": "1"}
                    if tool == "send_hr_emails":
                        env["JOBHUB_RUN_TIMEOUT"] = core.email_run_timeout(p, args.get("limit", 5))
                    res = core.spawn("task-" + tool, [core.PY, str(core.ROOT / "hub" / "toolrun.py"), tool, json.dumps(args)],
                                     core.ROOT, env, bool(args.get("dry_run", p["safety"]["dry_run_default"])), args)
                else:
                    res = _invoke("alarm", server.HANDLERS[tool], args)
            except Exception as e:  # noqa: BLE001 - one broken task must not stop the others
                res = {"error": f"{type(e).__name__}: {e}"}
            out.append({"task": task, "run_id": res.get("run_id"), "queued": bool(res.get("queued")),
                        "duplicate": bool(res.get("duplicate")), "error": res.get("error")})
    finally:
        core.dedupe_active_spawn.reset(token)
    return out


def alarm_run_now(a: dict) -> dict:
    if a.get("id"):
        al = next((x for x in alarms() if x["id"] == a["id"]), None)
        if not al:
            return {"error": f"unknown alarm id {a['id']}"}
    else:
        try:
            al = _clean({"time": "00:00", **a})
        except ValueError as e:
            return {"error": str(e)}
    if autopilot_stopped():
        return {"error": "kill-switch is on (data/STOP); turn it off first"}
    res = run_alarm(al)
    core.kv_set(f"alarm:{al.get('id', 'adhoc')}:result", {"at": datetime.now().isoformat(timespec="seconds"), "runs": res})
    return {"started": res}


def autopilot_stopped() -> bool:
    import autopilot
    return autopilot.stopped()


def _planned(al: dict, now: datetime) -> str:
    """The day (ISO date) of the alarm time that is due now: today's, or yesterday's while its catch-up time still runs
    past midnight. "" when none is."""
    hh, mm = (int(x) for x in al["time"].split(":"))
    for back in (0, 1):
        at = (now - timedelta(days=back)).replace(hour=hh, minute=mm, second=0, microsecond=0)
        if at <= now <= at + timedelta(minutes=CATCH_UP_MIN) and (not al["days"] or DAYS[at.weekday()] in al["days"]):
            return at.date().isoformat()
    return ""


def due_alarms(now: datetime) -> list:
    return [al for al in alarms() if al.get("enabled") and (day := _planned(al, now))
            and core.kv_get(f"alarm:{al['id']}:last") != day]


def next_with_offset(when: str | None) -> str | None:
    return datetime.fromisoformat(when).astimezone().isoformat(timespec="minutes") if when else None


def status() -> dict:
    try:
        p = core.load_profile()
    except Exception:  # noqa: BLE001
        p = {}
    out = {"thread_running": bool(_thread and _thread.is_alive()),
           "alarms": [dict(al, next=next_fire(al), last=core.kv_get(f"alarm:{al['id']}:result")) for al in alarms()]}
    # Keep the original wall-clock fields for existing clients. Convert each
    # occurrence at its own date so daylight saving changes keep the right offset.
    for alarm in out["alarms"]:
        alarm["next_at"] = next_with_offset(alarm["next"])
    for key, (section, _) in JOBS.items():
        hours = float((p.get(section) or {}).get("schedule_every_hours") or 0)
        last = core.kv_get(f"scheduler:{key}:last")
        nxt = (datetime.fromisoformat(last) + timedelta(hours=hours)).isoformat(timespec="minutes") if (last and hours) else None
        out[key] = {"every_hours": hours, "last": core.kv_get(f"scheduler:{key}:result"), "next": nxt if hours else None,
                    "next_at": next_with_offset(nxt)}
    return out


def _start_tick_thread() -> threading.Thread:
    t = threading.Thread(target=_loop, name="jobhub-scheduler", daemon=True)
    t.start()
    return t


def _start_queue_thread() -> threading.Thread:
    t = threading.Thread(target=_queue_loop, name="jobhub-queue", daemon=True)
    t.start()
    return t


def watchdog() -> list[str]:
    """Restart a dead scheduler thread once and log it."""
    global _thread, _queue_thread
    if os.environ.get("JOBHUB_SCHEDULER", "1") == "0" or _started_at is None:
        return []
    restarted = []
    if not (_thread and _thread.is_alive()) and "tick" not in _watchdog_restarted:
        _watchdog_restarted.add("tick")
        print("scheduler watchdog: restarting dead tick thread", flush=True)
        _thread = _start_tick_thread()
        restarted.append("tick")
    if not (_queue_thread and _queue_thread.is_alive()) and "queue" not in _watchdog_restarted:
        _watchdog_restarted.add("queue")
        print("scheduler watchdog: restarting dead queue thread", flush=True)
        _queue_thread = _start_queue_thread()
        restarted.append("queue")
    return restarted


def health_status() -> tuple[bool, str | None]:
    """Return (ok, reason) for /health based on scheduler thread liveness and heartbeats."""
    if os.environ.get("JOBHUB_SCHEDULER", "1") == "0" or _started_at is None:
        return True, None
    now = time.monotonic()
    in_grace = (now - _started_at) < HEARTBEAT_MAX_AGE_SEC
    for name, thr, hb in (("tick", _thread, _tick_heartbeat), ("queue", _queue_thread, _queue_heartbeat)):
        if not (thr and thr.is_alive()):
            return False, f"scheduler {name} thread is not alive"
        if not in_grace and (hb is None or (now - hb) > HEARTBEAT_MAX_AGE_SEC):
            return False, f"scheduler {name} heartbeat is stale"
    return True, None


def _loop() -> None:
    global _tick_heartbeat
    while True:
        try:
            tick()
        except Exception as e:  # noqa: BLE001
            print(f"scheduler tick failed: {type(e).__name__}: {e}", flush=True)
        _tick_heartbeat = time.monotonic()
        try:
            watchdog()
        except Exception as e:  # noqa: BLE001
            print(f"scheduler watchdog failed: {type(e).__name__}: {e}", flush=True)
        time.sleep(TICK_SEC)


def _queue_loop() -> None:
    """Start queued runs as soon as a slot frees up (every few seconds), independent of the minute-level scheduler."""
    global _queue_heartbeat
    while True:
        try:
            core.dispatch_queue()
        except Exception as e:  # noqa: BLE001
            print(f"queue dispatch failed: {type(e).__name__}: {e}", flush=True)
        try:
            import attention
            attention.notify_pending()  # "needs you" requests from bots that cannot send notifications themselves
        except Exception as e:  # noqa: BLE001
            print(f"attention notify failed: {type(e).__name__}: {e}", flush=True)
        try:
            import session_check
            session_check.resume_pending()  # applications that waited for a sign-in the owner just finished
        except Exception as e:  # noqa: BLE001
            print(f"resume after sign-in failed: {type(e).__name__}: {e}", flush=True)
        _queue_heartbeat = time.monotonic()
        try:
            watchdog()
        except Exception as e:  # noqa: BLE001
            print(f"scheduler watchdog failed: {type(e).__name__}: {e}", flush=True)
        time.sleep(QUEUE_TICK_SEC)


def start() -> bool:
    global _thread, _queue_thread, _started_at, _tick_heartbeat, _queue_heartbeat
    if os.environ.get("JOBHUB_SCHEDULER", "1") == "0":
        core.start_queue_dispatcher()  # N11: no alarms, but queued runs must still start
        return False
    if _thread and _thread.is_alive():
        return False
    try:
        core.clear_stale_browser_locks()  # locks left by a previous container / killed browser
        core.reconcile_stale_runs()  # finalize any runs whose processes died across restarts
    except Exception as e:  # noqa: BLE001
        print(f"startup stale cleanup failed: {e}", flush=True)
    _started_at = time.monotonic()
    _tick_heartbeat = None
    _queue_heartbeat = None
    _watchdog_restarted.clear()
    _queue_thread = _start_queue_thread()
    _thread = _start_tick_thread()
    return True
