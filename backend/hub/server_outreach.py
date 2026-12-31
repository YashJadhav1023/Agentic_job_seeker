"""job-hub tools: HR contacts, email outreach (Gmail) and company email discovery.

Imported by server.py, which re-exports every name (server.<name>).
"""
import json, os, random, re, time

import core
import autopilot
import composer
import contacts
import durable
import services
from server_apply import CITY_MAP


def find_hr_emails(a):
    values = {}
    for field in ("city", "state", "country", "industry"):
        value = a.get(field, "")
        if not isinstance(value, str):
            return {"error": f"{field} must be text"}
        value = " ".join(value.split())
        if len(value) > 100 or (value and not any(c.isalnum() for c in value)):
            return {"error": f"{field} must be a name of up to 100 characters"}
        values[field] = value
    city, state, country = (values[k] for k in ("city", "state", "country"))
    if not any((city, state, country)):
        return {"error": "Enter at least one location: country, state or city."}
    limit = a.get("limit", 100)
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
        return {"error": "limit must be a whole number from 1 to 100"}
    h = core.load_profile()["hr_outreach"]

    # Preserve legacy city aliases, but never replace an explicit location with
    # a similarly named city from the profile or the Indian city map.
    if city:
        known = [x for x in h.get("cities") or [] if isinstance(x, dict)]
        if city.casefold() in CITY_MAP:
            mapped_state, mapped_city = CITY_MAP[city.casefold()]
            known.append({"city": city, "state": mapped_state, "country": "India",
                          "display_city": mapped_city})
        for loc in known:
            if str(loc.get("city", "")).casefold() != city.casefold():
                continue
            if any(given and str(loc.get(k, "")).casefold() != given.casefold()
                   for k, given in (("state", state), ("country", country))):
                continue
            city = loc.get("display_city") or loc["city"]
            state = state or loc.get("state") or ""
            country = country or loc.get("country") or ""
            break

    industry = values["industry"]
    if industry.casefold() in ("all", "all industries", "any", "any industry"):
        industry = ""
    location = ", ".join(x for x in (city, state, country) if x)
    key = re.sub(r"[^a-z0-9]+", "-", location.lower()).strip("-")[:80] or "location"
    params = {"industry": industry, "country": country, "state": state, "city": city,
              "sizes": h["company_sizes"], "roles": ["hr"], "limit": limit, "verify": True}
    r = core.spawn("hr-" + key, [core.PY, str(core.ROOT / "hub" / "hr_runner.py"), json.dumps(params)],
                   core.ROOT, {}, True, params)
    r["location"] = location
    r["industry"] = industry or "All Industries"
    r["note"] = (r.get("note", "") + " Collects publicly published HR inboxes and confidence-labelled person emails; "
                 "unverified addresses remain unconfirmed.").strip()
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
    import selected_apply
    p = core.load_profile()
    if "dry_run" in a and type(a["dry_run"]) is not bool:
        return {"error": "dry_run must be true or false"}
    try:
        dry = selected_apply.dry_mode(a.get("dry_run"), p)
    except ValueError as exc:
        return {"error": str(exc)}
    limit = a.get("limit", 5)
    only_emails = None
    if "post_recipients" in a:
        scope = a["post_recipients"]
        if (not isinstance(scope, list) or not scope or len(scope) > 100
                or any(not isinstance(x, str) or not x.strip() for x in scope)):
            return {"error": "Invalid post recipient selection"}
        only_emails = {x.strip().lower() for x in scope}
    if type(limit) is not int or not 1 <= limit <= 100:
        return {"error": "limit must be a whole number from 1 to 100"}
    h = p["hr_outreach"]
    remaining = h["max_emails_per_day"] - core.sent_today()
    if not dry:
        try:
            core.check_email_not_paused()
        except core.EmailPaused as exc:
            return {"error": str(exc)}
        ok, why = core.real_actions_allowed(p)
        if not ok:
            return {"error": "sending blocked: " + why, "requested_dry_run": False,
                    "hint": "Review and confirm your profile to retry live; no preview was started."}
        if not autopilot.in_send_window(autopilot.cfg(p)):
            return {"error": "outside send window: " + autopilot.send_window_text(autopilot.cfg(p))}
        if remaining <= 0:
            return {"error": "daily email cap reached"}
        if not os.environ.get("JOBHUB_RUN_ID"):
            # Live sends wait 45-90 s between mails, far past the app's and Caddy's 300 s timeouts: run them in the
            # background (log + queue; two email runs never overlap) and send from there.
            # the child sends at most what its time limit covers (it recounts the daily remaining itself)
            args = {**a, "dry_run": False, "limit": min(limit, remaining)}
            r = core.spawn("task-send_hr_emails", [core.PY, str(core.ROOT / "hub" / "toolrun.py"), "send_hr_emails",
                                                   json.dumps(args)], core.ROOT,
                           {"PYTHONUNBUFFERED": "1", "JOBHUB_RUN_TIMEOUT": core.email_run_timeout(p, args["limit"])},
                           False, args)
            r["note"] = "Sending in the background; follow it with run_status."
            return r
    n = min(limit, max(remaining, 0)) if not dry else limit
    eligibility = {}
    recipients = (core.eligible_contacts(p, n, eligibility) if only_emails is None else
                  core.eligible_contacts(p, n, eligibility, only_emails=only_emails))
    out = []
    skipped = 0

    def outcome(**extra):
        return {"dry_run": dry, "results": out, "eligibility": eligibility,
                "emails_sent": sum(x.get("result") == "sent" for x in out),
                "drafts": len(out) if dry else 0,
                "email_failures": sum(str(x.get("result", "")).startswith("error:") for x in out),
                "skipped": skipped, **extra}

    eligibility["smtp_port_25"] = contacts.smtp_port_status()
    if not recipients:
        smtp = ("Outbound port 25 is blocked on this host, so only Microsoft 365 mailboxes can be verified; "
                if eligibility["smtp_port_25"] == "blocked" else "SMTP verification may be unavailable; ")
        return outcome(result="no eligible contacts",
                       note="No eligible contacts. Review the eligibility counts for mailbox verification, "
                            "confidence, suppression and company duplicate rules. " + smtp +
                            "unverified mailboxes are not sent to.")
    for i, ct in enumerate(recipients):
        role_title = ct.get("role") or (p["search"].get("keywords") or ["open position"])[0]
        mail = composer.compose(p, {"title": role_title, "company": ct.get("company", ""), "description": ""},
                                recruiter=ct.get("name", ""), cold=True)
        subject, body = mail["subject"], mail["body"]
        if dry:
            out.append({"to": ct["email"], "company": ct["company"], "confidence": ct["confidence"], "subject": subject,
                        "body_preview": body[:400]})
            continue
        try:
            core.dispatch_outreach(p, ct["email"], subject, body)
            res = "sent"
        except core.EmailPaused as exc:
            return outcome(error=str(exc), stopped=str(exc))
        except core.EmailRejected as exc:
            if (isinstance(exc, core.EmailBusy) or str(exc) == "daily email cap reached"
                    or str(exc).startswith("send window closed:")):
                return outcome(stopped=str(exc))
            skipped += 1
            out.append({"to": ct["email"], "company": ct["company"], "result": "skipped", "reason": str(exc)})
            continue
        except durable.SendUncertain as exc:
            res = "uncertain: " + str(exc)  # counts as sent, so this person is never written to twice
        except Exception as e:  # noqa: BLE001
            res = "error: " + type(e).__name__ + ": " + str(e)[:120]
            if durable.send_fault(e) == "service":  # mail itself does not work: the contacts keep their place
                services.down("mail", autopilot.mail_service_text(e), p)
                out.append({"to": ct["email"], "company": ct["company"], "result": res})
                return outcome(error=res, stopped=res)
        if res == "sent":
            services.up("mail")
        with core.db() as c:
            c.execute("UPDATE hr_contacts SET status=? WHERE email=?", ("error" if res.startswith("error") else "emailed", ct["email"]))
        out.append({"to": ct["email"], "company": ct["company"], "result": res})
        if res.startswith("uncertain"):
            return outcome(error=res, stopped=res)
        if i < len(recipients) - 1:
            lo, hi = h["send_delay_sec"]
            time.sleep(random.uniform(lo, hi))
    return outcome()


def send_email(a):
    import selected_apply
    p = core.load_profile()
    if "dry_run" in a and type(a["dry_run"]) is not bool:
        return {"error": "dry_run must be true or false"}
    try:
        dry = selected_apply.dry_mode(a.get("dry_run"), p)
    except ValueError as exc:
        return {"error": str(exc)}
    to = a.get("to")
    if not isinstance(to, str) or not contacts.EMAIL_RE.fullmatch(to.strip()):
        return {"error": "Exactly one valid recipient email address is required."}
    to = to.strip().lower()
    if contacts.is_junk_email(to):
        return {"error": "recipient is not a recruiting contact (opt-out / privacy / automated inbox)"}
    if dry:
        return {"dry_run": True, "from": p["hr_outreach"]["gmail_user"], "to": to, "subject": a["subject"],
                "attach_resume": a.get("attach_resume", True)}
    try:
        core.check_email_not_paused()
    except core.EmailPaused as exc:
        return {"error": str(exc)}
    ok, why = core.real_actions_allowed(p)
    if not ok:
        return {"error": "sending blocked: " + why}
    if not autopilot.in_send_window(autopilot.cfg(p)):
        return {"error": "outside send window: " + autopilot.send_window_text(autopilot.cfg(p))}
    if core.sent_today() >= p["hr_outreach"]["max_emails_per_day"]:
        return {"error": "daily email cap reached"}
    if contacts.is_suppressed(to):
        return {"error": "recipient is suppressed (opt-out / bounce)"}
    dom = contacts.domain_of(to)
    if autopilot.domain_recently_emailed(dom, p["hr_outreach"]["one_email_per_company_days"]):
        return {"error": "domain already emailed within the configured duplicate window"}
    if contacts.verify_email(to, p["hr_outreach"]["gmail_user"]) != "valid":
        return {"error": "Recipient mailbox could not be verified."}
    try:
        core.dispatch_outreach(p, to, a["subject"], a["body"], a.get("attach_resume", True))
    except (core.EmailPaused, core.EmailRejected, durable.SendUncertain) as exc:
        return {"error": str(exc)}
    return {"sent": True, "to": to}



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
