"""Alerts that must arrive once. The event writes its alert under a unique key (in its own transaction when it has one);
delivery is repeated until a channel accepts it or the alert is too old to be useful."""
from __future__ import annotations

import json
import time

import core

KEEP_DAYS = 90  # a key must outlive every mail window (14 days), so an old mail never alerts again
MAX_WAIT_SEC = 3600.0
_SCHEMA = """CREATE TABLE IF NOT EXISTS alerts(
  key TEXT PRIMARY KEY, title TEXT NOT NULL, text TEXT NOT NULL, data TEXT NOT NULL DEFAULT '{}', created REAL NOT NULL,
  expires REAL NOT NULL, sent_at REAL, attempts INTEGER NOT NULL DEFAULT 0, next_at REAL NOT NULL DEFAULT 0)"""


def queue(key: str, title: str, text: str, *, hours: float = 72, db=None, **data) -> bool:
    """Store one alert. False when this event was announced or queued before. db: the event's open transaction."""
    def put(c) -> bool:
        c.execute(_SCHEMA)
        now = time.time()
        return c.execute("INSERT OR IGNORE INTO alerts(key,title,text,data,created,expires) VALUES(?,?,?,?,?,?)",
                         (key, title, text, json.dumps(data), now, now + hours * 3600)).rowcount == 1
    if db is not None:
        return put(db)
    with core.db() as c:
        return put(c)


def withdraw(key: str) -> None:
    """The reason is over: an alert that did not get out yet would now be wrong."""
    with core.db() as c:
        c.execute(_SCHEMA)
        c.execute("DELETE FROM alerts WHERE key=? AND sent_at IS NULL", (key,))


def deliver(profile: dict | None = None, now=time.time) -> int:
    """Send every waiting alert that is due. -> how many a channel accepted."""
    import notify
    t, done = float(now()), 0
    with core.db() as c:
        c.execute(_SCHEMA)
        c.execute("DELETE FROM alerts WHERE created<?", (t - KEEP_DAYS * 86400,))
        due = [dict(r) for r in c.execute("SELECT * FROM alerts WHERE sent_at IS NULL AND expires>? AND next_at<=? "
                                          "ORDER BY created LIMIT 20", (t, t))]
        for r in due:  # taken before sending: two processes never send the same alert at the same moment
            r["mine"] = c.execute("UPDATE alerts SET attempts=attempts+1,next_at=? WHERE key=? AND sent_at IS NULL AND attempts=?",
                                  (t + min(MAX_WAIT_SEC, 60.0 * 2 ** min(r["attempts"], 6)), r["key"], r["attempts"])).rowcount
    for r in due:
        if not r["mine"]:
            continue
        try:
            ok = bool(notify.push(profile if profile is not None else core.load_profile(), r["title"], r["text"],
                                  **json.loads(r["data"] or "{}")))
        except Exception:  # noqa: BLE001 - a channel that fails is asked again later
            ok = False
        if ok:
            with core.db() as c:
                c.execute("UPDATE alerts SET sent_at=? WHERE key=?", (t, r["key"]))
            done += 1
    return done


def send(profile: dict | None, key: str, title: str, text: str, *, hours: float = 72, **data) -> bool:
    """Queue one alert and try it at once. False when it was known before. Never raises: an alert must not end a run."""
    try:
        new = queue(key, title, text, hours=hours, **data)
        if new:
            deliver(profile)
        return new
    except Exception as exc:  # noqa: BLE001
        print(f"alert not stored: {type(exc).__name__}", flush=True)
        return False
