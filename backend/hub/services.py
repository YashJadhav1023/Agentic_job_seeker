"""One state per shared service (mail, the server's browser, a board's search). A failure of the service belongs here,
never to the job that happened to meet it: the job keeps its place, the owner is told once per outage."""
from __future__ import annotations

import shutil

import core

DISK_LOW_MB = 500

# name -> (alert title, what it means and what the owner can do)
TEXTS = {
    "mail": ("Email is not working", "Emails wait and are sent when it works again."),
    "mail_read": ("The app cannot read your Gmail", "Replies, codes and confirmations are not seen until it works again."),
    "browser": ("Applications are paused: the browser does not start",
                "Nothing was sent. The jobs stay in line and are tried again in the next run."),
    "whatsapp": ("WhatsApp is not working", "Messages wait and are sent when it works again."),
    "disk": ("The server's disk is almost full", "Results, backups and new applications may fail until space is freed."),
    "naukri_search": ("Naukri search finds nothing", "The page could not be read, so new Naukri jobs may be missing."),
}


def _key(name: str) -> str:
    return f"service:{name}"


def state(name: str) -> dict:
    """{} while the service works, else {since, reason, failures}."""
    data = core.kv_get(_key(name), {}) or {}
    return data if isinstance(data, dict) else {}


def down(name: str, reason: str, profile: dict | None = None, *, after: int = 1) -> dict:
    """Record one failure and tell the owner once per outage, at the `after`-th failure in a row. Never raises."""
    import alerts
    try:
        cur = state(name)
        cur = {"since": cur.get("since") or core.now_iso(), "reason": str(reason)[:200],
               "failures": int(cur.get("failures") or 0) + 1,
               "after": min(after, int(cur.get("after") or after))}  # a milder failure later does not hide an outage already told
        core.kv_set(_key(name), cur)
        if cur["failures"] >= after:
            title, meaning = TEXTS.get(name, (f"{name} is not working", ""))
            alerts.send(profile, f"{_key(name)}:{cur['since']}", title, f"{cur['reason']} {meaning}".strip(), kind="service")
        return cur
    except Exception as exc:  # noqa: BLE001 - bookkeeping must not end a run
        print(f"service state of {name} not saved: {type(exc).__name__}", flush=True)
        return {"reason": str(reason)[:200], "failures": 1}


def up(name: str) -> None:
    """The service worked: the next failure is a new outage with its own alert. Never raises."""
    try:
        if old := state(name):
            core.kv_set(_key(name), {})
            import alerts
            alerts.withdraw(f"{_key(name)}:{old.get('since')}")
    except Exception as exc:  # noqa: BLE001
        print(f"service state of {name} not saved: {type(exc).__name__}", flush=True)


def disk_free_mb() -> int | None:
    try:
        return shutil.disk_usage(core.DB_PATH.parent).free // 1_000_000
    except OSError:
        return None


def check_disk(profile: dict | None = None) -> None:
    free = disk_free_mb()
    if free is None:
        return
    if free < DISK_LOW_MB:
        down("disk", f"{free} MB are free.", profile)
    elif free > 2 * DISK_LOW_MB:  # not at the edge: one alert, not one per change around the limit
        up("disk")


def down_now() -> dict:
    """{name: state} of every service the owner was told about, for the status screen: one failure of a site is no outage yet."""
    return {n: s for n in TEXTS if (s := state(n)) and int(s.get("failures") or 0) >= int(s.get("after") or 1)}
