"""A code, a receipt, a link or a company name is used only when its source says so and one candidate clearly wins."""
import json
import time
import uuid
from datetime import datetime, timezone

import pytest

import apply_confirm
import autopilot
import core
import llm
import post_analyzer
import verify_mail
from flow_world import ME, Imap, raw, world  # noqa: F401
from test_flow_ai_state import ai  # noqa: F401

pytestmark = pytest.mark.usefixtures("world")


def _uncertain(title="Data Engineer", company="Globex", url=None, ago=3 * 3600):
    url = url or f"https://careers.{company.lower()}.com/{uuid.uuid4().hex}"
    at = datetime.fromtimestamp(time.time() - ago, timezone.utc).astimezone().isoformat(timespec="seconds")
    with core.db() as db:
        jid = db.execute("INSERT INTO jobs(source,url,title,company,status,score,matched,apply_url) VALUES('career',?,?,?,'form_unconfirmed',80,'[]',?)",
                         (url, title, company, url)).lastrowid
        db.execute("INSERT INTO application_tasks(batch_id,job_id,method,target_url,dry_run,state,previous_status,created_at,updated_at,result) "
                   "VALUES(?,?,'career',?,0,'form_unconfirmed','new',?,?,?)", (uuid.uuid4().hex, jid, url, at, at,
                   json.dumps({"status": "unconfirmed", "submission_attempted": True, "submission_confirmed": False})))
    return jid


def _state(jid):
    with core.db() as db: return db.execute("SELECT state FROM application_tasks WHERE job_id=?", (jid,)).fetchone()[0]


def confirm(sender, subject, body, **kw):
    jid = _uncertain(**kw)
    apply_confirm.reconcile(ME, imap_factory=lambda: Imap([raw(sender, subject, body)]))
    return _state(jid)


def test_polite_unfortunately_in_a_receipt():
    assert confirm("Globex <jobs@globex.com>", "Thank you for applying to Globex",
                   "Thank you for applying for the Data Engineer position. We have received your application. Unfortunately, "
                   "due to the volume of applications we cannot reply to everyone individually.") == "applied"


@pytest.mark.parametrize("subject,body", [
    ("Thank you for your application", "We have received your application.\nPosition applied: Office Manager (Berlin)\nRegards, Globex"),
    ("Application received - Office Manager", "Thank you for your application. We will review it. Globex Talent Team"),
    ("Globex: application received", "Thank you for your interest in our Office Manager vacancy. We received your application."),
])
def test_receipt_for_another_job_at_the_same_company_confirms_nothing(subject, body):
    assert confirm("Globex <jobs@globex.com>", subject, body) == "form_unconfirmed"


@pytest.mark.parametrize("subject,body,code", [
    ("482913 is your verification code", "Use it to sign in to Acme. It expires in 10 minutes.", "482913"),
    ("482913 is your Acme verification code", "Enter this code to continue. (c) 2026 Acme Inc", "482913"),
    ("Your Acme code", "Your verification code:\n\n482 913\n\nIt is valid for 10 minutes.", "482913"),
    ("Your Acme code", "Your verification code: 482-913", "482913"),
    ("Acme: codigo de verificacion", "Su codigo de verificacion es 482913", "482913"),
    ("Acme Zugang", "Ihr Bestaetigungscode lautet: 482913", "482913"),
    ("Acme", "Votre code de verification est : 482913", "482913"),
    ("Acme verificatie", "Uw verificatiecode is 482913", "482913"),
    ("Your one-time code", "Hello, you asked for a verification code on 31 Dec 2026. Use 482913 to continue at Acme.", "482913"),
    ("Your Acme code", "Your verification code is A7K9Q2", "A7K9Q2"),
])
def test_code(subject, body, code):
    got = verify_mail.extract(subject, body, "careers.acme.com", "Acme <no-reply@acme.com>")
    assert got["code"] == code


def test_we_got_your_application_is_a_receipt():
    assert confirm("Globex <jobs@globex.com>", "We got your application",
                   "Thanks for your interest in Globex! We got your application for Data Engineer and will be in touch.") == "applied"


@pytest.mark.parametrize("body", ["Thank you for applying. Unfortunately you were not selected; we cannot reply to everyone.",
                                  "Thank you for your application. We regret to tell you that we move forward with other candidates."])
def test_a_rejection_is_still_no_receipt(body):
    assert confirm("Globex <jobs@globex.com>", "Your application to Globex", body) == "form_unconfirmed"


@pytest.mark.parametrize("body", ["We have received your application for the open position.", "We received your application. Our current openings are online.",
                                  "Thank you for your interest in our Data Engineer role. We received your application."])
def test_a_receipt_without_another_job_title_confirms(body):
    assert confirm("Globex <jobs@globex.com>", "Thank you for your application", body) == "applied"


@pytest.mark.parametrize("body", [
    "Your verification code was requested on 12/31/2026. Call +91 98765 43210 for help.", "Your code costs Rs. 4500 per year. (c) 2025-2026 Acme",
    "Your code is 482913 or your code is 771200"])
def test_no_clear_code_means_no_code(body):
    assert verify_mail.extract("Acme code", body, "careers.acme.com", "Acme <no-reply@acme.com>")["code"] is None


def test_invented_job_link_is_not_saved(ai, monkeypatch):
    import career_scan
    page = "https://careers.globex.com/jobs"
    md = "# Careers at Globex\n" + "We build things. " * 10 + "\n[Cloud Engineer](https://careers.globex.com/jobs/481) Pune\n"
    ai.reply = json.dumps({"jobs": [{"title": "Cloud Engineer", "location": "Pune", "url": "https://careers.globex.com/jobs/cloud-engineer-pune", "description": ""},
                                    {"title": "Platform Engineer", "location": "Pune", "url": "https://careers.globex.com/jobs/platform-engineer", "description": ""}]})
    monkeypatch.setattr(career_scan, "find_career_url", lambda d: page)
    monkeypatch.setattr(career_scan, "extract_jobs", lambda u: career_scan._extract_from_markdown(md))
    monkeypatch.setattr(autopilot, "location_mismatch", lambda *a: "")
    career_scan.scan_company(ME, "globex.com")
    with core.db() as db: urls = [r[0] for r in db.execute("SELECT url FROM jobs")]
    assert urls == ["https://careers.globex.com/jobs/481"]


def test_company_the_post_never_names_is_not_used(ai, monkeypatch):
    post = "We are hiring a DevOps Engineer in Pune with Jenkins and AWS. Send your resume to careers@initech.example"
    ai.reply = json.dumps([{"i": 0, "is_job_posting": True, "company": "Google", "role": "DevOps Engineer", "location": "Pune", "min_years": 2, "asks_resume_by_email": True, "match": True, "reason": "fits"}])
    p = {**ME, "applicant": {**ME["applicant"], "experience_years": 3}, "search": {**ME["search"], "locations": ["Pune"], "keywords": ["DevOps Engineer"]}}
    v = post_analyzer.analyze(p, [post], log=print)[0]
    assert v.get("company", "") != "Google"


@pytest.mark.parametrize("company,text,ok", [
    ("Acme Pvt. Ltd.", "ACME is hiring", True), ("Initech", "write to careers@initech.example", True), ("Blue Sky Labs", "see https://blueskylabs.example/jobs", True),
    ("Google", "We use Google-like search", True), ("Google", "We are hiring in Pune", False), ("", "anything", False)])
def test_the_company_stands_in_the_post(company, text, ok):
    assert post_analyzer._named_in(company, text) is ok
