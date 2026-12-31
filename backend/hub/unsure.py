"""Messages whose delivery is unknown, and jobs an old mail outage took out of the queue: the owner decides, never the app.
Nothing here sends anything. A message the owner calls "not sent" gives its job or contact back to the normal queue."""
from __future__ import annotations

import re

import core
import durable

STALE_MIN = 10  # a message still 'sending' after this belongs to a process that ended
# kind -> (table, address column, time column, state column)
KINDS = {"email": ("emails_sent", "to_email", "sent_at", "result"), "whatsapp": ("wa_log", "number", "at", "result"),
         "reply": ("email_replies", "from_email", "reviewed_at", "status")}
CHECK = {"email": "Look in Gmail's Sent folder.", "whatsapp": "Look in the WhatsApp chat.", "reply": "Look in Gmail's Sent folder."}
# How earlier versions stored a mail outage on the job. The first group failed before the message was handed over.
UNSENT_RX = re.compile(r"^error: (?:SMTPAuthenticationError|SMTPConnectError|SMTPHeloError|ConnectionRefusedError|gaierror|"
                       r"RuntimeError: Gmail app password missing|SMTP\w+: \(?(?:421|454)\b)", re.I)
UNKNOWN_RX = re.compile(r"^error: (?:TimeoutError|SMTPServerDisconnected|ConnectionResetError|ConnectionAbortedError|"
                        r"BrokenPipeError|SSL\w*Error|OSError)", re.I)


def _rows(db) -> list[dict]:
    out = []
    for kind, (table, address, at, state) in KINDS.items():
        want = "send_uncertain" if kind == "reply" else durable.UNCERTAIN
        out += [{"kind": kind, "id": r["id"], "to": r["address"], "at": r["at"], "subject": r["subject"], "check": CHECK[kind]}
                for r in db.execute(f"SELECT id,{address} AS address,{at} AS at,{'NULL' if kind == 'whatsapp' else 'subject'} AS subject "
                                    f"FROM {table} WHERE {state}=? ORDER BY id DESC LIMIT 200", (want,))]
    return out


def settle(minutes: float = STALE_MIN) -> int:
    """A message whose process ended while it was going out becomes 'unknown', and the owner is asked once per message."""
    import alerts
    import email_scanner
    email_scanner.settle_stuck_replies(minutes)
    new = 0
    with core.db() as db:
        for table, at in (("emails_sent", "sent_at"), ("wa_log", "at")):
            db.execute(f"UPDATE {table} SET result=? WHERE result=? AND julianday({at})<julianday('now',?)",
                       (durable.UNCERTAIN, durable.SENDING, f"-{minutes:g} minutes"))
        for m in _rows(db):
            new += alerts.queue(f"unsure:{m['kind']}:{m['id']}", "Was this message sent?",
                                f"The connection ended while a message to {m['to']} was going out. It is not sent again by itself. "
                                f"{m['check']} Then open the app and tap Sent or Not sent.", db=db, kind="message_unknown")
    return new


def outage_jobs() -> list[dict]:
    """Jobs an earlier version marked 'error' because mail did not work. maybe_sent: the message may have left."""
    out = []
    with core.db() as db:
        for r in db.execute("SELECT id,title,company,contact,reason,updated_at FROM jobs WHERE status='error' AND reason LIKE 'error: %' "
                            "ORDER BY id DESC LIMIT 1000"):
            unknown = bool(UNKNOWN_RX.match(r["reason"]))
            if unknown or UNSENT_RX.match(r["reason"]):
                out.append({"job_id": r["id"], "title": r["title"], "company": r["company"], "to": r["contact"] or "",
                            "at": r["updated_at"], "maybe_sent": unknown})
    return out


def waiting(_=None) -> dict:
    import email_scanner
    email_scanner._init_db()
    with core.db() as db:
        messages = _rows(db)
    return {"messages": messages, "outage_jobs": outage_jobs()}


def decide(kind: str, rid: int, sent: bool) -> dict:
    """The owner looked it up: record the message as sent, or give its job or contact back to the queue."""
    import email_scanner
    if kind not in KINDS or type(rid) is not int or type(sent) is not bool:
        return {"error": "kind must be email, whatsapp or reply; id a number; sent true or false"}
    email_scanner._init_db()
    now = core.now_iso()
    with core.db() as db:
        db.execute("BEGIN IMMEDIATE")
        table, address, at, state = KINDS[kind]
        row = db.execute(f"SELECT {address} AS address,{state} AS state FROM {table} WHERE id=?", (rid,)).fetchone()
        if not row or row["state"] != ("send_uncertain" if kind == "reply" else durable.UNCERTAIN):
            return {"error": "This message is already decided or does not exist."}
        if kind == "reply":
            db.execute("UPDATE email_replies SET status=?, sent_at=CASE WHEN ? THEN ? ELSE sent_at END WHERE id=?",
                       ("sent" if sent else "pending_review", sent, now, rid))
        else:
            db.execute(f"UPDATE {table} SET result=? WHERE id=?", (durable.SENT if sent else "not sent: the owner checked", rid))
        if kind == "email" and not sent:
            db.execute("UPDATE jobs SET status='scored',reason='',updated_at=? WHERE status='emailed' AND LOWER(contact)=LOWER(?) "
                       "AND reason LIKE 'Delivery could not be confirmed%'", (now, row["address"]))
            if not db.execute(f"SELECT 1 FROM emails_sent WHERE LOWER(to_email)=LOWER(?) AND result IN {durable.MAYBE_SENT}", (row["address"],)).fetchone():
                db.execute("UPDATE hr_contacts SET status='new' WHERE LOWER(email)=LOWER(?) AND status='emailed'", (row["address"],))
            dom = row["address"].rpartition("@")[2].lower()
            if not db.execute(f"SELECT 1 FROM emails_sent WHERE LOWER(domain)=? AND result IN {durable.MAYBE_SENT}", (dom,)).fetchone():
                # A run in between met this open message and skipped the company's jobs as already written to.
                db.execute("UPDATE jobs SET status='scored',reason='',updated_at=? WHERE status='skip' AND (LOWER(reason) LIKE ? "
                           "OR reason LIKE 'domain already emailed%' AND LOWER(contact)=LOWER(?))",
                           (now, f"already emailed {dom} within %", row["address"]))
        if kind == "whatsapp":
            db.execute("UPDATE wa_contacts SET status=?,note='',sent_at=CASE WHEN ? THEN ? ELSE sent_at END WHERE number=? AND status='failed'",
                       ("sent" if sent else "new", sent, now, row["address"]))
    return {"ok": True, "kind": kind, "id": rid, "sent": sent}


def retry_outage(job_ids=None, every: bool = False) -> dict:
    """Put these jobs back in line ('scored'); the next run then handles them within all its limits. `every` leaves out the
    ones whose message may have been sent: those need the owner's own tap each."""
    known = {j["job_id"]: j for j in outage_jobs()}
    ids = [i for i, j in known.items() if not j["maybe_sent"]] if every else [i for i in job_ids or [] if i in known]
    with core.db() as db:
        done = [i for i in ids if db.execute("UPDATE jobs SET status='scored',reason='',updated_at=? WHERE id=? AND status='error'",
                                             (core.now_iso(), i)).rowcount]
    return {"done": done, "skipped": [i for i in job_ids or [] if i not in done]}
