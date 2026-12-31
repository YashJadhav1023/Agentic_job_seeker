"""job-hub tools: alarms and scheduler, run queue / status / cancel, 'needs you' requests, form answers, tracker report.

Imported by server.py, which re-exports every name (server.<name>).
"""
import json
import time
from datetime import datetime

import core
import scheduler


def queue_status(_):
    return core.queue_state()


def attention_list(_):
    import attention
    items = attention.pending()
    for r in items:
        r.pop("value", None)
        if isinstance(r.get("expect"), str):
            try:
                parsed = json.loads(r["expect"]) if r["expect"].strip() else {}
                r["expect"] = parsed if isinstance(parsed, dict) else {}
            except (ValueError, TypeError):
                r["expect"] = {}
        r["needs_value"] = r["kind"] in attention.VALUE_KINDS
        r["has_image"] = bool(r.get("has_image"))
        r["image_url"] = f"/api/v1/attention/{r['id']}/image" if r["has_image"] else ""
        r["qtype"] = r.get("qtype") or ""
        r["open_url"] = "" if r["needs_value"] else attention.open_link(r["id"])
        r["minutes_left"] = max(0, int((r.pop("expires") - time.time()) // 60))
    return {"requests": items, "available": attention.available()}


def waiting_decisions(_):
    import unsure
    return unsure.waiting()


def decide_message(a):
    import unsure
    return unsure.decide(a.get("kind"), a.get("id"), a.get("sent"))


def retry_outage_jobs(a):
    import unsure
    return unsure.retry_outage(a.get("job_ids"), every=a.get("all") is True)


def attention_history(a):
    import attention
    return attention.history(int((a or {}).get("hours") or 24))


def form_questions(a):
    import form_qa
    return {"questions": form_qa.all_questions_for_display() if (a or {}).get("all") else form_qa.pending_for_display()}


def form_answer(a):
    import form_qa
    import selected_apply
    try:
        qid = int(a["id"])
        country = str((a or {}).get("country") or "")
        saved = form_qa.save_answer(qid, a["answer"], country=country)
        if saved:
            rows = [q for q in form_qa.all_questions() if q.get("id") == qid]
            comp = rows[0].get("company", "") if rows else ""
            scope = rows[0].get("scope", "") if rows else ""
            if not rows or str(rows[0].get("answer") or "").strip():  # a "No" to a confirmation answers nothing yet
                import question_guard
                selected_apply.release_qa_holds(company=comp, scope=scope)
                question_guard.release_waiting(qid)
        return {"saved": saved}
    except ValueError as e:
        return {"error": str(e)}


def attention_resolve(a):
    import attention
    if str(a.get("value") or "").strip():
        rid = int(a["id"])
        result = attention.answer_or_remember(rid, a["value"])
        # Preserve the existing successful OTP response contract.
        if result["closed"] and attention.get(rid)["kind"] == "otp":
            return {"closed": True}
        return result
    return {"closed": attention.resolve(int(a["id"]), a.get("status") or "skipped")}


def alarm_list(_):
    st = scheduler.status()
    return {"alarms": st["alarms"], "tasks": scheduler.TASKS, "server_time": datetime.now().isoformat(timespec="minutes")}


def alarm_set(a):
    result = scheduler.alarm_set(a)
    if "alarm" in result:
        al = result["alarm"]
        result["alarm"] = dict(al, next=result["next"], next_at=scheduler.next_with_offset(result["next"]),
                               last=core.kv_get(f"alarm:{al['id']}:result"))
    return result


def alarm_delete(a):
    return scheduler.alarm_delete(a)


def alarm_run_now(a):
    return scheduler.alarm_run_now(a)


def run_status(a):
    return core.run_status(a["run_id"], a.get("tail", 40))


def tracker_report(_):
    """Everything in one report: today's counters, 7-day trend, jobs by stage, contacts, recent emails and runs."""
    from datetime import timedelta
    from automation_progress import progress
    core.sync_applications()
    days = [(datetime.now() - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(6, -1, -1)]
    with core.db() as c:
        automation = progress(c)
        hr = {r["status"]: r["n"] for r in c.execute("SELECT status, COUNT(*) n FROM hr_contacts GROUP BY status")}
        sent = [dict(r) for r in c.execute("SELECT to_email,subject,sent_at,result FROM emails_sent ORDER BY id DESC LIMIT 10")]
        runs = [dict(r) for r in c.execute("SELECT id,kind,started,dry_run FROM runs ORDER BY started DESC LIMIT 10")]
        jobs = {r["status"]: r["n"] for r in c.execute("SELECT status, COUNT(*) n FROM jobs GROUP BY status")}
        by_src = {r["source"]: r["n"] for r in c.execute("SELECT source, COUNT(*) n FROM jobs GROUP BY source")}
        apps = {r["platform"]: r["n"] for r in c.execute("SELECT platform, COUNT(*) n FROM applications WHERE status='applied' GROUP BY platform")}
        mails_by_day = {r["d"]: r["n"] for r in c.execute(
            "SELECT substr(sent_at,1,10) d, COUNT(*) n FROM emails_sent WHERE result='sent' GROUP BY d")}
        apps_by_day = {r["d"]: r["n"] for r in c.execute(
            "SELECT substr(at,1,10) d, COUNT(*) n FROM applications WHERE status='applied' GROUP BY d")}
        total_sent = c.execute("SELECT COUNT(*) FROM emails_sent WHERE result='sent'").fetchone()[0]
        failed = c.execute("SELECT COUNT(*) FROM emails_sent WHERE result LIKE 'error%'").fetchone()[0]
        top = [dict(r) for r in c.execute(
            "SELECT id,title,company,score,status FROM jobs WHERE status IN ('scored','queued') ORDER BY score DESC LIMIT 5")]
    return {"applications_today": core.applied_today(), "emails_sent_today": core.sent_today(),
            "automation_7d": automation,
            "totals": {"emails_sent": total_sent, "emails_failed": failed, "applications": sum(apps.values()),
                       "jobs_found": sum(jobs.values()), "hr_contacts": sum(hr.values())},
            "applications_by_platform": apps, "jobs_by_status": jobs, "jobs_by_source": by_src,
            "last_7_days": [{"day": d, "emails": mails_by_day.get(d, 0), "applications": apps_by_day.get(d, 0)} for d in days],
            "hr_contacts_by_status": hr, "top_waiting_jobs": top, "recent_emails": sent, "recent_runs": runs,
            "queue": core.queue_state(), "brain_hint": "Write this summary to brain note projects/job-hub-progress (no secrets)."}


def cancel_run(a):

    return core.cancel_run(a["run_id"])


def scheduler_status(_):
    return scheduler.status()
