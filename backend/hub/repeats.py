"""A change the phone sends twice is done once. The first reply can be lost on the way back; the owner taps again, or the
app sends the request again. The app gives every tap an Idempotency-Key and the same key gets the same reply.

An older app sends no key. For the few actions whose repeat would change something, the same body counts as the same tap
until the phone has looked at the state again: from then on the owner answers what is shown now."""
from __future__ import annotations

import hashlib
import os
import time
import uuid

import core

HEADER = "idempotency-key"
KEEP_SEC = 24 * 3600
SAME_BODY_SEC = 120
PENDING_SEC = 600  # a request that never recorded an end (the server stopped) may be done again after this
MAX_REPLY = 256 * 1024
BY_BODY = ("/api/v1/form-questions/answer", "/api/v1/tools/attention_resolve", "/api/v1/tools/alarm_set", "/api/v1/tools/form_answer")
LOOKS = ("/api/v1/form-questions", "/api/v1/review", "/api/v1/tools/attention_list", "/api/v1/tools/alarm_list",
         "/api/v1/tools/form_questions", "/api/v1/tools/hub_status")
_BOOT = uuid.uuid4().hex


def _db():
    c = core.db()
    c.execute("CREATE TABLE IF NOT EXISTS client_requests(id TEXT PRIMARY KEY, by_body INTEGER NOT NULL, boot TEXT NOT NULL,"
              "status INTEGER, reply BLOB, at REAL NOT NULL)")
    return c


def request_id(method: str, path: str, auth: str, header: str, body: bytes) -> tuple[str, bool]:
    """-> (id of this action or '', whether only its text identifies it)."""
    tap = str(header or "").strip()[:200]
    if not tap and path not in BY_BODY:
        return "", False
    raw = b"\x1f".join((method.encode(), path.encode(), auth.encode(), tap.encode() if tap else b"\x00" + body))
    return hashlib.sha256(raw).hexdigest(), not tap


def begin(rid: str, by_body: bool, now: float | None = None) -> tuple[str, tuple | None]:
    """-> ("new", None) do it; ("done", (status, reply)) answer this again; ("busy", None) it is being done right now."""
    now = time.time() if now is None else now
    with _db() as c:
        c.commit()
        c.execute("BEGIN IMMEDIATE")
        c.execute("DELETE FROM client_requests WHERE at<? OR (by_body=1 AND status IS NOT NULL AND at<?)", (now - KEEP_SEC, now - SAME_BODY_SEC))
        row = c.execute("SELECT * FROM client_requests WHERE id=?", (rid,)).fetchone()
        if row and row["status"] is not None:
            return "done", (row["status"], bytes(row["reply"] or b""))
        if row and row["boot"] == _BOOT + str(os.getpid()) and now - row["at"] < PENDING_SEC:
            return "busy", None
        c.execute("INSERT OR REPLACE INTO client_requests(id,by_body,boot,at) VALUES(?,?,?,?)",
                  (rid, int(by_body), _BOOT + str(os.getpid()), now))
    return "new", None


def finish(rid: str, by_body: bool, status: int, reply: bytes) -> None:
    """Keep a definite reply. A server error, or a refusal without a key, may be tried again."""
    keep = status < 500 and status not in (401, 429) and len(reply) <= MAX_REPLY and (status < 300 or not by_body)
    with _db() as c:
        if keep:
            c.execute("UPDATE client_requests SET status=?,reply=?,at=? WHERE id=?", (status, reply, time.time(), rid))
        else:
            c.execute("DELETE FROM client_requests WHERE id=?", (rid,))


def looked() -> None:
    """The phone reads the current state: an equal answer after this is a new answer."""
    with _db() as c:
        if c.execute("SELECT 1 FROM client_requests WHERE by_body=1 AND status IS NOT NULL LIMIT 1").fetchone():
            c.execute("DELETE FROM client_requests WHERE by_body=1 AND status IS NOT NULL")
