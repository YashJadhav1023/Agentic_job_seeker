"""Hiring-post routing. No external job site, mail server or real account."""
import json
from types import SimpleNamespace

import contacts
import core
import post_scanner as posts
import review_inbox
import server
import server_outreach


def test_email_links_are_validated_and_recruiter_intent_matters():
    links = ["mailto:?subject=Hi", "mailto:jobs%40acme.test?subject=Cloud",
             "mailto:me@my.test", "mailto:recruiter@gmail.com", "mailto:noreply@acme.test"]
    assert posts._post_mail("", links, "me@my.test", False) == ["jobs@acme.test"]
    asks = bool(posts.ASKS_EMAIL.search("Email me at recruiter@gmail.com"))
    assert posts._post_mail("jobs [at] acme [dot] test", links, "me@my.test", asks) == [
        "jobs@acme.test", "recruiter@gmail.com"]


def test_wrapped_link_lands_on_the_only_posting():
    def short(url, **kwargs):
        assert url == "https://lnkd.in/example" and kwargs["allow_redirects"] is False
        return SimpleNamespace(text='<a href="https://jobs.acme.test/open/1?a=b&amp;c=d" class="artdeco-button">Go</a>')

    target = posts.clean_link("https://www.linkedin.com/safety/go/?url=https%3A%2F%2Flnkd.in%2Fexample", http=short)
    assert target == "https://jobs.acme.test/open/1?a=b&c=d"
    assert posts._post_target(["https://www.linkedin.com/", "https://apply.jobnewspost.com/", target]) == [target]
    assert posts._post_target(["https://www.linkedin.com/jobs/view/1234567890/"]) == [
        "https://www.linkedin.com/jobs/view/1234567890"]
    assert posts.clean_link("https://lnkd.in/example", http=lambda *a, **k: SimpleNamespace(
        headers={"Location": "https://jobs.acme.test/job/2"})) == "https://jobs.acme.test/job/2"


def test_scoped_post_send_keeps_verification_and_never_selects_an_unrelated_contact(monkeypatch):
    profile = {"hr_outreach": {"max_emails_per_day": 10, "one_email_per_company_days": 60,
                               "min_confidence": "high"}, "search": {"keywords": ["Developer"]}}
    monkeypatch.setattr(core, "load_profile", lambda: profile)
    with core.db() as db:
        for email in ("old@other.test", "jobs@acme.test", "hr@blocked.test"):
            db.execute("INSERT INTO hr_contacts(email,domain,confidence,status) VALUES(?,?,'high','new')",
                       (email, email.split("@")[1]))
        db.execute("INSERT INTO suppression(key,reason,at) VALUES('blocked.test','owner',?)", (core.now_iso(),))
    checked = []
    monkeypatch.setattr(contacts, "verify_email", lambda e, *_: checked.append(e) or "valid")
    monkeypatch.setattr(server_outreach.composer, "compose", lambda *a, **kw: {"subject": "Hello", "body": "Hello"})
    monkeypatch.setattr(contacts, "smtp_port_status", lambda: "blocked")
    result = server_outreach.send_hr_emails({"dry_run": True, "post_recipients": ["jobs@acme.test", "hr@blocked.test"]})
    assert checked == ["jobs@acme.test"]
    assert [r["to"] for r in result["results"]] == checked
    assert "suppressed" in " ".join(core.outreach_notes(result))
    assert "error" in server_outreach.send_hr_emails({"dry_run": True, "post_recipients": []})


def test_post_results_follow_each_accepted_lane_and_preserve_skips(monkeypatch):
    links = [f"https://acme.test/careers/{i}" for i in range(5)]
    leads = [{"role": f"Cloud Engineer {i}", "links": [url]} for i, url in enumerate(links)]
    leads.extend([{"links": ["https://www.linkedin.com/"]}, {"links": links[:2]},
                  {"emails": ["jobs@acme.test"]}, {"emails": ["jobs@other.test"]}])
    with core.db() as db:
        db.execute("INSERT INTO jobs(url,status,reason) VALUES(?,'skip','owner skip')", (links[-1],))

    def enqueue(args, **kwargs):
        ids = args["job_ids"]
        assert len(ids) == 4
        return {"run_id": "one", "run_ids": ["one", "two", "three"],
                "job_run_ids": dict(zip(map(str, ids), ["one", "two", "three"])),
                "skipped": [{"job_id": ids[-1], "reason": "Route limit reached."}]}

    def mail(args):
        assert args["post_recipients"] == ["jobs@acme.test", "jobs@other.test"]
        return {"results": [{"to": "jobs@acme.test", "result": "sent"}], "emails_sent": 1}

    monkeypatch.setattr(server, "apply_to_jobs", enqueue)
    monkeypatch.setattr(server, "send_hr_emails", mail)
    result = posts.auto_apply({}, leads, False)
    details = core._sanitize_run_details(posts.build_post_details({}, leads, result, {"queries": 1, "posts": 9, "new": 9}))
    findings = details["post_findings"]
    assert [f["apply_status"] for f in findings] == [
        "queued", "queued", "queued", "needs_review", "needs_review", "no_link", "needs_review", "emailed", "needs_review"]
    assert findings[3]["apply_reason"] == "Route limit reached."
    with core.db() as db:
        assert db.execute("SELECT status FROM jobs WHERE url=?", (links[-1],)).fetchone()[0] == "skip"
        for item, state, confirmed in zip(findings, ["applied", "needs_review", "applied"], [True, False, False]):
            db.execute("INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,"
                       "previous_status,created_at,updated_at,result) VALUES('batch',?,?,'career','',0,?,'scored',?,?,?)",
                       (item["job_id"], item["application_run_id"], state, core.now_iso(), core.now_iso(),
                        json.dumps({"status": state, "reason": "Missing form", "submission_confirmed": confirmed})))
    core._refresh_post_findings(details)
    assert [f["apply_status"] for f in findings[:3]] == ["applied", "needs_review", "needs_review"]
    assert findings[1]["application_run_id"] == "two"
    assert findings[1]["apply_reason"] == "Missing form"


def test_company_site_is_not_a_question():
    result = {"status": "unresolved", "reason_code": "company_site_manual"}
    assert review_inbox._need_for("requires_input", result) == "company_site"
    assert review_inbox._need_for("form_unconfirmed", result) == "check_sent"
    assert review_inbox._need_for("requires_input", {"status": "unresolved"}) == "answer"


def test_new_publication_upgrades_only_same_employer_unhandled_leads():
    with core.db() as db:
        for i, status in enumerate(["new", "emailed", "new", "new"]):
            email = f"hiring{i}@acme.test"
            db.execute("INSERT INTO hr_contacts(email,company,domain,confidence,status) VALUES(?,?,?,'low',?)",
                       (email, "Acme", "acme.test", status))
            if i == 2:
                db.execute("INSERT INTO suppression(key,reason,at) VALUES(?, 'owner', ?)", (email, core.now_iso()))
            contacts.record_publication(db, email, "Acme" if i != 3 else "Other", "post", "public hiring post: Acme")
        assert [r[0] for r in db.execute("SELECT confidence FROM hr_contacts ORDER BY id")] == [
            "high", "low", "low", "low"]


def test_old_post_run_recovers_two_lanes_without_guessing_by_position(tmp_path):
    rid = "applications-selected-123"
    path = tmp_path / "old.log"
    path.write_text("AUTO-APPLY " + json.dumps({"jobs": {"job_run_ids": {"1": rid, "2": rid + "b"}}}))
    findings = [{"role": title, "apply_status": "queued"} for title in ("Cloud", "DevOps", "Other")]
    with core.db() as db:
        for i, item in enumerate(reversed(findings[:2]), 1):
            db.execute("INSERT INTO jobs(id,title,source,url) VALUES(?,?,'post',?)",
                       (i, item["role"], f"https://acme.test/job/{i}"))
            db.execute("INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,"
                       "previous_status,created_at,updated_at,result) VALUES('batch',?,?,'career','',0,'needs_review','scored',?,?,?)",
                       (i, rid if i == 1 else rid + "b", core.now_iso(), core.now_iso(), '{"reason":"No form"}'))
    core._refresh_post_findings({"post_findings": findings}, path)
    assert [f.get("job_id") for f in findings] == [2, 1, None]
    assert [f["apply_status"] for f in findings[:2]] == ["needs_review", "needs_review"]
