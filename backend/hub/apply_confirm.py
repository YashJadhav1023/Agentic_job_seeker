"""Confirm uncertain live applications from the employer's confirmation email (read-only Gmail).

A live attempt that may have submitted but showed no confirmation ends as `form_unconfirmed` / `needs_review` and is
never retried. When the employer (or its ATS / job board) later mails "thank you for applying", this marks that one
attempt applied. Rules:
  * only live tasks (dry_run=0) whose result says submission_attempted, updated within `days`;
  * the mail is sent after the attempt was reserved, reads as an application confirmation and not a rejection;
  * it comes from the employer's own domain, or from a known ATS / job-board sender and names the employer;
  * when the mail names a job title it must match the task's title; a mail that fits two attempts confirms nothing.
A receipt that proves nothing is put to the owner once, for one job, and only when it names that job's employer, comes
from the employer's own domain, or names the job on the third-party site that took the application.
Nothing from the mail is stored except a short hash of its Message-ID. It never sends mail or starts an application.
"""
from __future__ import annotations

import hashlib
from html import unescape
import json
import re
import time
from datetime import datetime, timezone
from email.utils import parseaddr
from urllib.parse import urlparse

import core
import verify_mail
from career_apply_fields import title_matches
from career_apply_select import BOARD_RX

CONFIRM_RX = re.compile(
    r"thank(?:s| you) for (?:applying|your application|submitting your application)"
    r"|application (?:has been |was )?(?:received|submitted)"
    r"|(?:we )?(?:have |'ve )?(?:received|got) your application"
    r"|your application (?:was|has been) (?:sent|submitted|received)"
    r"|(?:successfully|you) (?:applied|submitted your application)"
    r"|application confirmation", re.I)
REJECT_RX = re.compile(
    r"unfortunately|regret|not (?:been )?(?:selected|shortlisted)|not (?:be )?(?:moving|move) forward"
    r"|(?:move|moving|proceed|proceeding) (?:forward )?with other|other candidates|no longer (?:being )?considered", re.I)
# "Unfortunately we cannot reply to everyone" is politeness, not a rejection.
POLITE_RX = re.compile(r"[^.!?\n]*\b(?:unfortunately|regret)\b[^.!?\n]*\b(?:reply|respond|answer|contact|get back|feedback|individual)[^.!?\n]*", re.I)
# Senders that confirm on behalf of many employers; their mail must name the employer.
ATS_SENDERS = {"myworkday.com", "workday.com", "myworkdayjobs.com", "greenhouse.io", "greenhouse-mail.io", "lever.co",
               "ashbyhq.com", "smartrecruiters.com", "smartrecruitersmail.com", "icims.com", "taleo.net",
               "successfactors.com", "successfactors.eu", "sapsf.com", "sapsf.eu",
               "oraclecloud.com", "oracle.com", "avature.net", "rippling.com",
               "workable.com", "workablemail.com", "jobvite.com", "bamboohr.com",
               "zohorecruit.com", "zohorecruit.in", "darwinbox.in", "eightfold.ai",
               "phenompeople.com", "teamtailor-mail.com", "recruitee-mail.com",
               "contactrh.com", "contacthr.com", "ripplehire.com",
               "naukri.com", "linkedin.com", "indeed.com", "indeedemail.com",
               "recruitify.ai"}
ATS_HOSTS = {s for s in ATS_SENDERS} | {"jobs.lever.co", "ashbyhq.com", "jobvite.com", "workable.com", "keka.com", "kekamail.com"}
COMPANY_SUFFIX_RX = re.compile(r"\b(pvt|private|ltd|limited|inc|llc|llp|plc|corp|corporation|co|company|gmbh)\b\.?", re.I)
TITLE_RX = re.compile(
    r"(?:application|applying|applied)\s+(?:for|to)\s+(?:the\s+)?(?:(?:position|role|job|post|opening)\s+(?:of\s+)?)?[:\-]?\s*"
    r"(?P<t>[^\n.,;!|()]{3,80})"
    r"|(?:position|role|job title)\s*[:\-]\s*(?P<u>[^\n.,;!|()]{3,80})", re.I)
TITLE_CUT_RX = re.compile(r"\s+(?:position|role|job|opening|at|with|in|has|was|is|on)\b.*$", re.I)
# Other places where a receipt names its job: "Position applied: X", "Application received - X", "our X vacancy".
OTHER_TITLE_RX = re.compile(
    r"(?:position|role|job|vacancy)\s+(?:applied(?:\s+for)?|title|name)\s*[:\-]\s*(?P<a>[^\n.,;!|()]{3,80})"
    r"|application\s+(?:received|submitted|confirmation)\s*[:\-\u2013]\s*(?P<b>[^\n.,;!|()]{3,80})"
    r"|\b(?:our|the)\s+(?P<c>[a-z][^\n.,;!|():]{2,60}?)\s+(?:vacancy|opening|position|role)\b", re.I)
# ... and where only a word for a profession tells a title from other text: a part of the subject ("Office Manager - your
# application"), a line "Job: X", "your interest in X at Acme".
JOB_NOUN_RX = re.compile(r"\b(?:engineer|developer|programmer|manager|analyst|architect|consultant|lead|head|director|officer|executive|specialist|"
                         r"administrator|associate|assistant|intern|trainee|designer|scientist|technician|coordinator|supervisor|recruiter|accountant|"
                         r"operator|tester|representative|advisor|adviser|writer|editor|nurse|teacher|driver|clerk|sre|devops)s?\b", re.I)
SUBJECT_TALK_RX = re.compile(r"\b(?:application|applying|applied|thanks?|your?|we|team|careers?|received|confirmation)\b", re.I)
LOOSE_TITLE_RX = re.compile(r"^\s*(?:job|vacancy|opening|title|requisition)\s*[:\-]\s*(?P<a>[^\n,;!|()]{3,80})"
                            r"|\binterest(?:ed)? in (?:the |our |an? )?(?P<b>[^\n.,;!|():]{3,80}?)(?=\s+(?:at|with|in|here|role|position)\b|[\n.,;!|():]|$)", re.I | re.M)
VAGUE_TITLE_RX = re.compile(r"^(?:(?:open|current|advertised|above|relevant|right|best|following|same|next|new|vacant|respective|applied|"
                            r"mentioned|desired|specific|job|status|of|your|a|an|suitable|any)\b\s*)+$", re.I)
GENERIC_TITLES = {"us", "our team", "the company", "this job", "this position", "this role", "this opening"}
SKEW = 60


def _ts(iso: str) -> float:
    try:
        return datetime.fromisoformat(iso).astimezone(timezone.utc).timestamp()
    except (TypeError, ValueError):
        return 0.0


def _company(name: str) -> str:
    """'Globex Pvt. Ltd.' -> 'globex'."""
    return " ".join(re.sub(r"[^a-z0-9& ]+", " ", COMPANY_SUFFIX_RX.sub(" ", (name or "").lower())).split())


def _names_company(company: str, text: str) -> bool:
    c = _company(company)
    if len(c) < 3:
        return False
    return re.search(r"(?<![a-z0-9])" + r"[\s\-]*".join(map(re.escape, c.split())) + r"(?![a-z0-9])", text.lower()) is not None


def _employer_sites(db, job: dict, target: str) -> set:
    sites = set()
    for url in (job.get("apply_url"), target, job.get("url")):
        host = (urlparse(url or "").hostname or "").lower()
        site = verify_mail._site(host) if host else ""
        if site and not BOARD_RX.search(host) and site not in ATS_HOSTS:
            sites.add(site)
    return sites | _known_sites(db, job.get("company"))


def _known_sites(db, company: str) -> set:
    row = db.execute("SELECT domain FROM domains WHERE company=?", (company or "",)).fetchone()
    return {verify_mail._site(row["domain"])} if row and row["domain"] else set()


def _named_title(text: str, company: str) -> str:
    for m in TITLE_RX.finditer(text):
        t = TITLE_CUT_RX.sub("", (m.group("t") or m.group("u") or "").strip()).strip(" :-'\"")
        # "applying to Acme" names the employer, not a job; "the open position" names nothing
        if len(t) >= 3 and not VAGUE_TITLE_RX.match(t) and not _names_company(company, t) and t.lower() not in GENERIC_TITLES:
            return t
    return ""


def _other_title(text: str, company: str) -> str:
    for m in OTHER_TITLE_RX.finditer(text):
        t = " ".join((m.group("a") or m.group("b") or m.group("c") or "").split()).strip(" :-'\"")
        if len(t) >= 3 and not VAGUE_TITLE_RX.match(t) and not _names_company(company, t) and t.lower() not in GENERIC_TITLES:
            return t
    parts = [p for p in re.split(r"\s+[-\u2013|]\s+|:\s*", text.partition("\n")[0]) if not SUBJECT_TALK_RX.search(p)]
    for t in [*parts, *(m.group("a") or m.group("b") for m in LOOSE_TITLE_RX.finditer(text))]:
        t = " ".join(t.split()).strip(" :-'\"")
        if len(t.split()) <= 8 and JOB_NOUN_RX.search(t) and not _names_company(company, t):
            return t
    return ""


def _from_employer(c: dict, sender: str, text: str) -> bool:
    frm = verify_mail._sender_site(sender)
    if not frm:
        return False
    if frm in c["sites"]:
        return True
    return frm in ATS_SENDERS and _names_company(c["company"], text)


def _about_employer(c: dict, mail: dict, text: str) -> bool:
    """The mail is about this employer: it names it, or the employer's own domain sent it. A recruiter or job site that
    took the application (its address is in the job's link) writes for many employers, so its domain alone says nothing."""
    from career_resolve import owned_registrable_domain
    frm = verify_mail._sender_site(mail["sender"])
    return (frm in c.get("known", ()) or owned_registrable_domain(f"https://{frm}/", c["company"])
            or _names_company(c["company"], f"{parseaddr(mail['sender'])[0]}\n{text}"))


def _html_to_text(raw: str) -> str:
    cleaned = re.sub(r"<(style|script)\b.*?</\1\s*>", " ", raw or "", flags=re.I | re.S)
    cleaned = re.sub(r"</?(?:br|p|div|li|tr|td|th|h[1-6])\b[^>]*>", "\n", cleaned, flags=re.I)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    return "\n".join(" ".join(line.split()) for line in unescape(cleaned).splitlines() if line.strip())


def _workday_tenant_match(c: dict, sender: str, text: str) -> bool:
    """A rebranded employer may still send receipts from its old Workday tenant."""
    if c.get("method") != "career":
        return False
    target = re.match(r"^https://([a-z0-9-]+)\.wd\d+\.myworkdayjobs\.com/", c.get("target_url", ""), re.I)
    if not target or parseaddr(sender)[1].lower() != target[1].lower() + "@myworkday.com":
        return False
    # No employer name in the message. Require a complete role, never a
    # substring (e.g. Senior Cloud Engineer) or a generic acknowledgement.
    named = _named_title(text, c["company"])
    return bool(named) and named.casefold().split() == c["title"].casefold().split()


def _is_receipt(text: str) -> bool:
    return bool(CONFIRM_RX.search(text)) and not REJECT_RX.search(POLITE_RX.sub(
        lambda m: m.group() if REJECT_RX.search(re.sub(r"unfortunately|regret", " ", m.group(), flags=re.I)) else " ", text))


def _pick(cands: list, mail: dict) -> dict | None:
    """The one attempt this mail confirms, or None when it fits none or more than one."""
    text = f"{mail['subject']}\n{_html_to_text(mail['body'])}"
    if not _is_receipt(text):
        return None
    if verify_mail._sender_site(mail["sender"]) == "kekamail.com":
        # Keka redirects away from the numbered posting after Submit. Its
        # receipt names the role in the subject and employer in the message.
        match = re.match(r"^\s*application for (.+?) received\b", mail["subject"], re.I)
        if not match:
            return None
        title = " ".join(match[1].casefold().split())
        matches = [c for c in cands if mail["sent_at"] >= c["attempt_at"] - SKEW
                   and c.get("method") == "career"
                   and re.match(r"^https://[a-z0-9-]+\.keka\.com/careers/jobdetails/\d+(?:[/?#]|$)",
                                c.get("target_url", ""), re.I)
                   and _names_company(c["company"], text)
                   and " ".join(c["title"].casefold().split()) == title]
        return matches[0] if len(matches) == 1 else None
    eligible = [c for c in cands if mail["sent_at"] >= c["attempt_at"] - SKEW]
    fits = [c for c in eligible if _from_employer(c, mail["sender"], text)]
    if verify_mail._sender_site(mail["sender"]) == "myworkday.com":
        tenant = [c for c in eligible if _workday_tenant_match(c, mail["sender"], text)]
        if not fits:
            return tenant[0] if len(tenant) == 1 else None
        if any(c not in fits for c in tenant):
            return None  # sender and displayed employer point to different tasks
    if not fits:
        return None
    if len(fits) == 1:
        c = fits[0]
        named = _named_title(text, c["company"])
        if named:
            return c if title_matches(c["title"], named, need=0.75) else None
        other = _other_title(text, c["company"])  # a receipt for another job there proves nothing about this one
        if not title_matches(c["title"], text, need=0.75) and (other or not _about_employer(c, mail, text)):
            return None
        return c
    titled = [c for c in fits if c["title"] and title_matches(c["title"], text, need=0.75)]
    if len(titled) == 1:
        return titled[0]
    if len(titled) > 1:
        flat = " ".join(text.casefold().split())
        exact = []
        for c in titled:
            t = " ".join((c["title"] or "").casefold().split())
            if len(t) >= 5 and re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", flat):
                exact.append((t, c))
        # Drop shorter exact titles subsumed by a longer matched title (e.g. "Cloud Engineer" inside "Senior Cloud Engineer").
        dom = [c for t, c in exact if not any(t2 != t and t in t2 for t2, _ in exact)]
        if len(dom) == 1:
            return dom[0]
    return None


def _maybe(cands: list, mail: dict) -> list:
    """Open attempts this receipt could belong to although it does not prove it, the likeliest first. The owner is asked
    about the first one only; nothing is recorded."""
    text = f"{mail['subject']}\n{_html_to_text(mail['body'])}"
    if not _is_receipt(text):
        return []
    out = []
    for c in cands:
        if c["open"] and mail["sent_at"] >= c["attempt_at"] - SKEW and _from_employer(c, mail["sender"], text):
            named = _named_title(text, c["company"]) or _other_title(text, c["company"])
            titled = bool(c["title"]) and title_matches(c["title"], named or text, need=0.4 if named else 0.75)
            if titled or not named and _about_employer(c, mail, text):
                out.append((not titled, mail["sent_at"] - c["attempt_at"], c))  # a receipt follows its application closely
    return [c for *_, c in sorted(out, key=lambda x: x[:2])]


def _mail_key(mail: dict) -> str:
    subject = " ".join(str(mail["subject"]).split())[:120]
    return hashlib.sha256((mail["message_id"] or f"{subject}|{mail['sent_at']}").encode()).hexdigest()[:16]


def _offered(db, key: str) -> bool:
    """This mail was put to the owner before, for whatever job. A question the app itself took back counts as never asked."""
    import alerts
    db.execute(alerts._SCHEMA)
    if db.execute("SELECT 1 FROM kv WHERE key=?", (f"receipt_moved:{key}",)).fetchone():
        return bool(db.execute("SELECT 1 FROM application_tasks WHERE instr(result,?) AND instr(result,'\"maybe_receipt\"')", (f'"{key}"',)).fetchone())
    return bool(db.execute("SELECT 1 FROM alerts WHERE key=? OR key LIKE ?", (f"maybe_receipt:{key}", f"maybe_receipt:%:{key}")).fetchone()
                or db.execute("SELECT 1 FROM application_tasks WHERE instr(result,?) AND (instr(result,'\"maybe_receipt\"') "
                              "OR instr(result,'\"not_receipts\"'))", (f'"{key}"',)).fetchone())


def _ask(c: dict, mail: dict, others: list) -> None:
    """Keep the mail with the attempt: the review card then asks 'Is this for this job?', answered with one tap.
    others: open attempts it could belong to as well; the card names them, so a Yes is not given to the wrong one."""
    import alerts
    subject = " ".join(str(mail["subject"]).split())[:120]
    key = _mail_key(mail)
    receipt = {"key": key, "subject": subject, "from": parseaddr(mail["sender"])[1][:120],
               "at": datetime.fromtimestamp(mail["sent_at"], timezone.utc).isoformat(timespec="seconds"),
               **({"also": [{"job_id": o["job_id"], "title": o["title"], "company": o["company"]} for o in others[:5]]} if others else {})}
    with core.db() as db:
        db.execute("BEGIN IMMEDIATE")
        if _offered(db, key):
            return
        state, kept = c["state"], c["result"]
        if state == "reviewed_not_submitted":  # he said "not sent" and the employer writes: it is open again, so nothing goes out twice
            if db.execute("UPDATE jobs SET status='form_unconfirmed',updated_at=? WHERE id=? AND status NOT IN ('applied','emailed','queued')",
                          (core.now_iso(), c["job_id"])).rowcount != 1:
                return
            state, kept = "form_unconfirmed", {**kept["previous_outcome"], "submission_attempted": True}
        changed = db.execute("UPDATE application_tasks SET state=?,result=? WHERE id=? AND state=?",
                             (state, json.dumps({**kept, "maybe_receipt": receipt}), c["task_id"], c["state"])).rowcount
        if changed:
            db.execute("DELETE FROM kv WHERE key=?", (f"receipt_moved:{key}",))
            also = f" You also have an open application there for {others[0]['title']}." if others else ""
            alerts.queue(f"maybe_receipt:{key}", "Is this for this job?",
                         f"{c['company']}: \"{subject}\" may confirm your application for {c['title']}.{also} Open the job and tap Yes or No.",
                         db=db, kind="review", job_id=c["job_id"])
            c["result"]["maybe_receipt"] = receipt


def _withdraw(c: dict, key: str) -> None:
    """An older version put one mail to several jobs: the question goes from the job it does not fit. The job stays open."""
    with core.db() as db:
        db.execute("BEGIN IMMEDIATE")
        if ((c["result"].get("maybe_receipt") or {}).get("key") == key and refuse_receipt(db, c["job_id"], key)):
            c["result"].pop("maybe_receipt", None)
            c["result"]["not_receipts"] = [*c["result"].get("not_receipts", []), key][-50:]
            db.execute("INSERT OR REPLACE INTO kv(key,value) VALUES(?,?)", (f"receipt_moved:{key}", core.now_iso()))


def refuse_receipt(db, job_id: int, key: str = "") -> bool:
    """The owner says the offered mail is not for this job: the attempt stays open and this mail is not offered for it again."""
    row = db.execute("SELECT id,result FROM application_tasks WHERE job_id=? ORDER BY id DESC LIMIT 1", (job_id,)).fetchone()
    try:
        result = json.loads((row["result"] if row else "") or "{}")
    except ValueError:
        return False
    receipt = result.pop("maybe_receipt", None) if isinstance(result, dict) else None
    if not receipt or key and receipt.get("key") != key:
        return False
    result["not_receipts"] = [*result.get("not_receipts", []), receipt.get("key") or receipt.get("at")][-50:]
    db.execute("UPDATE application_tasks SET result=? WHERE id=?", (json.dumps(result), row["id"]))
    return True


# "Not sent" of the owner is his word, not a proof: the employer's own receipt still counts, or a second application follows.
OPEN_STATES = ("form_unconfirmed", "needs_review", "reviewed_not_submitted")


def candidates(days: int, now=time.time) -> list:
    """Live attempts in the window. Open ones (uncertain, submission attempted) may be confirmed; already applied ones
    only compete, so a vague mail that fits an applied attempt and an open one confirms neither."""
    cutoff = now() - days * 86400
    out = []
    with core.db() as db:
        rows = db.execute("SELECT t.*,j.title,j.company,j.url AS job_url,j.apply_url FROM application_tasks t "
                          "JOIN jobs j ON j.id=t.job_id WHERE t.dry_run=0 "
                          "AND (t.state IN ('form_unconfirmed','needs_review','applied','already_applied') OR t.state='reviewed_not_submitted' "
                          "AND t.id=(SELECT MAX(id) FROM application_tasks WHERE job_id=t.job_id)) "
                          "ORDER BY t.id").fetchall()
        for r in rows:
            try:
                result = json.loads(r["result"] or "{}")
            except ValueError:
                continue
            if _ts(r["updated_at"]) < cutoff:
                continue
            is_open = r["state"] in OPEN_STATES
            earlier = result.get("previous_outcome") if r["state"] == "reviewed_not_submitted" else None
            if isinstance(earlier, dict):
                result = {**result, "submission_attempted": earlier.get("submission_attempted"), "copilot": earlier.get("copilot"),
                          "owner_submitted_at": earlier.get("owner_submitted_at") or r["created_at"], "owner_help": earlier.get("owner_help")}
            if is_open and result.get("submission_attempted") is not True:
                continue
            job = {"url": r["job_url"], "apply_url": r["apply_url"], "company": r["company"]}
            # A Copilot attempt starts when the owner submitted, not when its (reused) task was created.
            # Open rows marked before owner_submitted_at existed carry that time in updated_at.
            started = result.get("owner_submitted_at") or (
                r["updated_at"] if is_open and result.get("copilot") else r["created_at"])
            out.append({"task_id": r["id"], "job_id": r["job_id"], "state": r["state"], "method": r["method"],
                        "target_url": r["target_url"], "title": r["title"] or "", "company": r["company"] or "",
                        "attempt_at": _ts(started), "result": result, "open": is_open,
                        "sites": _employer_sites(db, job, r["target_url"]), "known": _known_sites(db, r["company"])})
    return out


def _confirm(c: dict, mail: dict) -> bool:
    import career_apply
    result = {**c["result"], "status": "applied", "state": "applied", "submission_confirmed": True,
              "confirmed_by": "email",
              "confirmation_at": datetime.fromtimestamp(mail["sent_at"], timezone.utc).isoformat(timespec="seconds"),
              "confirmation_ref": hashlib.sha256(mail["message_id"].encode()).hexdigest()[:12] if mail["message_id"] else "",
              "reason": "Confirmed by the employer's application email."}
    for old in ("reason_code", "reviewed_by", "reviewed_at", "review_note", "previous_outcome"):  # no longer the current outcome
        result.pop(old, None)
    # A mail confirmation never makes an assisted attempt hands-free. Rows written before the owner_help fix in
    # career_apply.run_batch still say owner_help False after an interrupted assisted retry; its reason marks them.
    # shortcut: the reason text is the only marker on those old rows; drop this once they are past the report window.
    if c["result"].get("owner_help") is True or c["result"].get("reason") == career_apply.ASSISTED_INTERRUPTED:
        result["owner_help"] = True
    with core.db() as db:
        changed = db.execute("UPDATE application_tasks SET state='applied',result=?,updated_at=? WHERE id=? AND state=?",
                             (json.dumps(result), core.now_iso(), c["task_id"], c["state"])).rowcount
        row = db.execute("SELECT * FROM jobs WHERE id=?", (c["job_id"],)).fetchone() if changed else None
    if not changed:
        return False
    if row:
        job = {**dict(row), "board_url": row["url"], "url": c["target_url"]}
        career_apply.record(job, {"status": "applied", "submission_confirmed": True, "submission_attempted": True,
                                  "reason": "Confirmed by the employer's application email."},
                            False, platform=c["method"] if c["method"] in ("career", "linkedin", "naukri") else "career",
                            keep_attempt_time=True)
    return True


def reconcile(profile: dict, days: int = 14, imap_factory=None, now=time.time) -> dict:
    """-> {"checked", "confirmed": [job_id, ...], "skipped"}. Read-only on mail; never sends or applies."""
    everyone = candidates(days, now)
    cands = [c for c in everyone if c["open"]]
    out = {"checked": 0, "confirmed": [], "skipped": 0}
    if not cands:
        return out
    mails = verify_mail.fetch_since(profile, min(c["attempt_at"] for c in cands), imap_factory=imap_factory)
    if mails is None:
        return {**out, "skipped": len(cands), "reason": "gmail not linked"}
    if error := getattr(mails, "error", ""):  # nothing was checked, so do not say so
        return {**out, "skipped": len(cands), "error": error}
    out["checked"] = len(cands)
    for mail in sorted(mails, key=lambda m: m["sent_at"]):
        c = _pick(everyone, mail)
        if c and c["open"] and _confirm(c, mail):
            c["open"] = False  # now an applied attempt: still competes for later mails
            out["confirmed"].append(c["job_id"])
        fits = _maybe(everyone, mail) if not c else []
        key = _mail_key(mail)
        for other in everyone:
            if other["open"] and (not fits or other is not fits[0]) and (other["result"].get("maybe_receipt") or {}).get("key") == key:
                _withdraw(other, key)
        for maybe in fits[:1]:
            if not maybe["result"].get("maybe_receipt"):
                _ask(maybe, mail, fits[1:])
    out["skipped"] = len(cands) - len(out["confirmed"])
    return out
