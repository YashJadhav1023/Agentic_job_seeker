"""job-hub tools: HR contacts, email outreach (Gmail) and company email discovery.

Imported by server.py, which re-exports every name (server.<name>).
"""
import json, os, random, re, time

import core
import autopilot
import composer
import contacts
from server_apply import CITY_MAP


def find_hr_emails(a):
    p = core.load_profile()
    h = p["hr_outreach"]
    key = a["city"].strip().lower()
    known = {str(x.get("city", "")).lower(): x for x in h.get("cities") or [] if isinstance(x, dict)}
    if key in known:
        state, city, country = known[key].get("state", ""), known[key]["city"], known[key].get("country", "India")
    elif key in CITY_MAP:
        (state, city), country = CITY_MAP[key], "India"
    else:
        return {"error": f"add {a['city']!r} to hr_outreach.cities in the profile ({{country, state, city}}) first"}
    key = re.sub(r"[^a-z0-9]+", "-", key)
    params = {"industry": a.get("industry") or h["industries"][0], "country": country, "state": state, "city": city,
              "sizes": h["company_sizes"], "roles": ["hr"], "limit": max(1, min(int(a.get("limit", 100)), 100)), "verify": True}
    r = core.spawn("hr-" + key, [core.PY, str(core.ROOT / "hub" / "hr_runner.py"), json.dumps(params)],
                   core.ROOT, {}, True, params)
    r["note"] = "Collects only publicly published HR inboxes and pattern-inferred person emails (confidence-labelled)."
    return r


def add_hr_contact(a):
    import re
    e = a["email"].strip().lower()
    if not re.fullmatch(r"[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}", e):
        return {"error": "invalid email"}
    domain = e.split("@")[1]
    if domain in ("gmail.com", "yahoo.com", "outlook.com", "hotmail.com") and not a.get("post_asks_for_resume"):
        return {"error": "personal-mailbox address stored only when the post explicitly asks candidates to email it (post_asks_for_resume=true)"}
    conf = "high" if a.get("post_asks_for_resume") else "medium"
    with core.db() as c:
        cur = c.execute("INSERT OR IGNORE INTO hr_contacts(email,name,role,company,domain,city,confidence,note,kind,found_at)"
                        " VALUES(?,?,?,?,?,?,?,?,?,?)", (e, "", a.get("role", "Hiring post"), a.get("company", ""), domain,
                        a.get("city", ""), conf, "public hiring post: " + a["source_url"][:200], "post", core.now_iso()))
    return {"stored": bool(cur.rowcount), "email": e, "confidence": conf}


def list_hr_contacts(a):
    rank = core.CONF_RANK[a.get("min_confidence", "low")]
    with core.db() as c:
        rows = [dict(r) for r in c.execute("SELECT email,name,role,company,city,confidence,note,kind,status FROM hr_contacts "
                                           "WHERE (?='' OR status=?) ORDER BY id DESC LIMIT ?",
                                           (a.get("status", ""), a.get("status", ""), a.get("limit", 50)))]
    rows = [r for r in rows if core.CONF_RANK.get(r["confidence"], 0) >= rank]
    return {"count": len(rows), "contacts": rows}


def send_hr_emails(a):
    p = core.load_profile()
    dry = a.get("dry_run", p["safety"]["dry_run_default"])
    h = p["hr_outreach"]
    remaining = h["max_emails_per_day"] - core.sent_today()
    if not dry:
        ok, why = core.real_actions_allowed(p)
        if not ok:
            return {"error": "sending blocked: " + why, "hint": "use dry_run=true to preview drafts"}
        if not autopilot.in_send_window(autopilot.cfg(p)):
            return {"error": "outside send window: " + autopilot.send_window_text(autopilot.cfg(p))}
        if remaining <= 0:
            return {"error": "daily email cap reached"}
        if not os.environ.get("JOBHUB_RUN_ID"):
            # Live sends wait 45-90 s between mails, far past the app's and Caddy's 300 s timeouts: run them in the
            # background (log + queue; two email runs never overlap) and send from there.
            # the child sends at most what its time limit covers (it recounts the daily remaining itself)
            args = {**a, "dry_run": False, "limit": min(a.get("limit", 5), remaining)}
            r = core.spawn("task-send_hr_emails", [core.PY, str(core.ROOT / "hub" / "toolrun.py"), "send_hr_emails",
                                                   json.dumps(args)], core.ROOT,
                           {"PYTHONUNBUFFERED": "1", "JOBHUB_RUN_TIMEOUT": core.email_run_timeout(p, args["limit"])},
                           False, args)
            r["note"] = "Sending in the background; follow it with run_status."
            return r
    n = min(a.get("limit", 5), max(remaining, 0) if not dry else a.get("limit", 5))
    contacts = core.eligible_contacts(p, n)
    if not contacts:
        return {"result": "no eligible contacts (run find_hr_emails first, or lower min_confidence in profile.yaml)"}
    out = []
    for i, ct in enumerate(contacts):
        if not dry and not autopilot.in_send_window(autopilot.cfg(p)):  # a long run can outlast the window
            return {"dry_run": dry, "results": out,
                    "stopped": "send window closed: " + autopilot.send_window_text(autopilot.cfg(p))}
        role_title = ct.get("role") or (p["search"].get("keywords") or ["open position"])[0]
        mail = composer.compose(p, {"title": role_title, "company": ct.get("company", ""), "description": ""},
                                recruiter=ct.get("name", ""), cold=True)
        subject, body = mail["subject"], mail["body"]
        if dry:
            out.append({"to": ct["email"], "company": ct["company"], "confidence": ct["confidence"], "subject": subject,
                        "body_preview": body[:400]})
            continue
        try:
            core.send_via_gmail(p, ct["email"], subject, body)
            res = "sent"
        except Exception as e:  # noqa: BLE001
            res = "error: " + type(e).__name__ + ": " + str(e)[:120]
        with core.db() as c:
            c.execute("INSERT INTO emails_sent(to_email,domain,subject,sent_at,result) VALUES(?,?,?,?,?)",
                      (ct["email"], ct["domain"], subject, core.now_iso(), res))
            c.execute("UPDATE hr_contacts SET status=? WHERE email=?", ("emailed" if res == "sent" else "error", ct["email"]))
        out.append({"to": ct["email"], "company": ct["company"], "result": res})
        if res != "sent" and "password" in res.lower():
            break
        if i < len(contacts) - 1:
            lo, hi = h["send_delay_sec"]
            time.sleep(random.uniform(lo, hi))
    return {"dry_run": dry, "results": out}


def send_email(a):
    p = core.load_profile()
    dry = a.get("dry_run", p["safety"]["dry_run_default"])
    if dry:
        return {"dry_run": True, "from": p["hr_outreach"]["gmail_user"], "to": a["to"], "subject": a["subject"],
                "attach_resume": a.get("attach_resume", True)}
    ok, why = core.real_actions_allowed(p)
    if not ok:
        return {"error": "sending blocked: " + why}
    if not autopilot.in_send_window(autopilot.cfg(p)):
        return {"error": "outside send window: " + autopilot.send_window_text(autopilot.cfg(p))}
    if core.sent_today() >= p["hr_outreach"]["max_emails_per_day"]:
        return {"error": "daily email cap reached"}
    if contacts.is_suppressed(a["to"]):
        return {"error": f"recipient {a['to']} is suppressed (opt-out / bounce)"}
    dom = a["to"].split("@")[-1].lower()
    from datetime import datetime, timedelta
    cutoff = (datetime.now() - timedelta(days=p["hr_outreach"]["one_email_per_company_days"])).isoformat()
    with core.db() as c:
        if c.execute("SELECT 1 FROM emails_sent WHERE domain=? AND result='sent' AND sent_at>=?", (dom, cutoff)).fetchone():
            return {"error": f"domain {dom} already emailed within {p['hr_outreach']['one_email_per_company_days']} days"}
    core.send_via_gmail(p, a["to"], a["subject"], a["body"], a.get("attach_resume", True))
    with core.db() as c:
        c.execute("INSERT INTO emails_sent(to_email,domain,subject,sent_at,result) VALUES(?,?,?,?,?)",
                  (a["to"], dom, a["subject"], core.now_iso(), "sent"))
    return {"sent": True, "to": a["to"]}



def _job(job_id):
    with core.db() as c:
        r = c.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    return dict(r) if r else None


def find_contact(a):
    p = core.load_profile()
    mail_from = p["hr_outreach"]["gmail_user"]
    if a.get("job_id") is not None:
        j = _job(a["job_id"])
        if not j:
            return {"error": f"unknown job_id {a['job_id']}"}
        company, jd, site = j["company"], j["description"] or "", j["company_site"] or ""
    else:
        company, jd, site = a.get("company", ""), a.get("jd_text", ""), a.get("website", "")
    if not company and not jd:
        return {"error": "give company, jd_text or job_id"}
    return {"company": company, "candidates": contacts.find_contacts(company, jd, site, mail_from, probe=a.get("probe", True)),
            "note": "high = in the JD or published on the company site; medium = role inbox that passed an SMTP probe; "
                    "low = unconfirmed (never auto-sent)."}


def verify_email(a):
    p = core.load_profile()
    return {"email": a["email"], "result": contacts.verify_email(a["email"], p["hr_outreach"]["gmail_user"]),
            "suppressed": contacts.is_suppressed(a["email"]) if "@" in a["email"] else False}


def compose_email(a):
    p = core.load_profile()
    if a.get("job_id") is not None:
        j = _job(a["job_id"])
        if not j:
            return {"error": f"unknown job_id {a['job_id']}"}
        src, rec = {"linkedin": "LinkedIn", "naukri": "Naukri"}.get(j["source"], j["source"]), j.get("recruiter", "")
    else:
        j = {"title": a.get("title", ""), "company": a.get("company", ""), "description": a.get("jd_text", "")}
        src, rec = a.get("source", ""), ""
        if not (j["title"] or j["description"]):
            return {"error": "give job_id, or title + jd_text"}
    m = composer.compose(p, j, source=src, recruiter=rec, cold=a.get("cold", False))
    return {"subject": m["subject"], "body": m["body"], "matched_skills": m["matched"],
            "attachment": p["applicant"]["resume_path"], "note": "Not sent. The resume PDF is attached automatically when sent."}


def generate_linkedin_pitch(a):
    p = core.load_profile()
    if a.get("job_id") is not None:
        j = _job(a["job_id"])
        if not j:
            return {"error": f"unknown job_id {a['job_id']}"}
        role, co, jd, rec = j.get("title", ""), j.get("company", ""), j.get("description", ""), j.get("recruiter", "")
    else:
        role = a.get("title", "")
        co = a.get("company", "")
        jd = a.get("jd_text", "")
        rec = a.get("recruiter", "")
    pitch = composer.compose_linkedin_pitch(p, jd_text=jd, role=role, company=co, recruiter=rec)
    return {"pitch": pitch, "length": len(pitch), "max_allowed": 300, "candidate": p["applicant"]["name"]}


def suppress_contact(a):
    contacts.suppress(a["email_or_domain"], a.get("reason", "manual"))
    return {"suppressed": a["email_or_domain"].lower()}


def find_company_emails(a):
    import company_finder
    return company_finder.find_company_emails(
        company=a.get("company", ""),
        domain=a.get("domain", ""),
        names=a.get("names"),
        roles=a.get("roles"),
        check_prefixes=a.get("check_prefixes", True),
        crawl_depth=a.get("crawl_depth", 8),
        verify=a.get("verify", True),
        limit=a.get("limit", 100),
    )


def mailscout_find_emails(a):
    import mailscout_tool
    return mailscout_tool.run_mailscout(
        domain=a["domain"],
        names=a.get("names"),
        check_prefixes=a.get("check_prefixes", True),
        check_variants=a.get("check_variants", True),
        check_catchall=a.get("check_catchall", True),
        normalize=a.get("normalize", True),
        smtp_timeout=a.get("smtp_timeout", 2),
        num_threads=a.get("num_threads", 5),
    )


def verdict_email_tool(a):
    import verdict_tool
    return verdict_tool.run_verdict(
        action=a.get("action", "discover"),
        domain=a.get("domain", ""),
        email=a.get("email", ""),
        person=a.get("person", ""),
        mail_from=a.get("mail_from", "probe@localhost"),
    )


def lead_finder_search(a):
    import lead_finder_tool
    return lead_finder_tool.run_lead_finder(
        domain=a.get("domain", ""),
        company=a.get("company", ""),
        industry=a.get("industry", ""),
        city=a.get("city", ""),
        country=a.get("country", ""),
        roles=a.get("roles"),
        company_sizes=a.get("company_sizes"),
        limit=a.get("limit", 5),
        verify=a.get("verify", True),
    )
