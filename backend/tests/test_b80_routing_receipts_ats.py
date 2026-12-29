"""Build 80 tests: receipt disambiguation, Workday /apply preflight, ATS host registry,
DataDome iframe detection, and stuck-step character-counter filtering."""
from __future__ import annotations

import json
import time
import uuid
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import format_datetime
from urllib.parse import urlsplit

import pytest

import apply_confirm
import ats_preflight
import career_apply_browser
import career_apply_js
import career_resolve
import core
import selected_apply
import verify_mail
from ats import portals

PROFILE = {"hr_outreach": {"gmail_user": "me@example.com"}}
T0 = time.time() - 3600


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).astimezone().isoformat(timespec="seconds")


def _task(title, company, url, state="form_unconfirmed", attempted=True, created=T0, method="linkedin"):
    with core.db() as db:
        jid = db.execute(
            "INSERT INTO jobs(source,url,title,company,status,score,matched,apply_url) VALUES(?,?,?,?,?,80,'[]',?)",
            (method, url, title, company, "form_unconfirmed" if state == "form_unconfirmed" else "applied", url),
        ).lastrowid
        db.execute(
            "INSERT INTO application_tasks(batch_id,job_id,method,target_url,dry_run,state,previous_status,"
            "created_at,updated_at,result) VALUES(?,?,?,?,0,?,?,?,?,?)",
            (uuid.uuid4().hex, jid, method, url, state, "new", _iso(created), _iso(created + 30),
             json.dumps({"status": "unconfirmed" if state == "form_unconfirmed" else "applied",
                         "submission_attempted": attempted, "submission_confirmed": state == "applied"})),
        )
        db.execute(
            "INSERT INTO applications(platform,title,company,location,url,status,at) VALUES(?,?,?,?,?,?,?)",
            (method, title, company, "", url, "unconfirmed" if state == "form_unconfirmed" else "applied",
             _iso(created + 30)),
        )
    return jid


def _mail(sender, subject, body, sent_at):
    m = EmailMessage()
    m["From"] = sender
    m["To"] = "me@example.com"
    m["Subject"] = subject
    m["Message-ID"] = f"<{uuid.uuid4().hex}@mail.example>"
    m["Date"] = format_datetime(datetime.fromtimestamp(sent_at, timezone.utc))
    m.set_content(body)
    return m.as_bytes()


class FakeImap:
    def __init__(self, inbox):
        self.boxes = {"INBOX": list(inbox), "[Gmail]/Spam": []}
        self.box = None

    def login(self, user, pw):
        pass

    def select(self, box, readonly=False):
        self.box = box
        return "OK", [b"1"]

    def search(self, charset, *criteria):
        n = len(self.boxes[self.box])
        return "OK", [" ".join(str(i + 1) for i in range(n)).encode()]

    def fetch(self, num, what):
        return "OK", [(b"1", self.boxes[self.box][int(num) - 1])]

    def logout(self):
        pass


@pytest.fixture
def gmail(monkeypatch):
    monkeypatch.setattr(core, "read_secret", lambda name: "app pass word" if name == "gmail_app_password" else None)


def test_apply_confirm_exact_title_tiebreak_prefers_longest_unique_match(gmail):
    cloud = _task("Cloud Engineer", "Acme", "https://www.linkedin.com/jobs/view/1")
    senior = _task("Senior Cloud Engineer", "Acme", "https://www.linkedin.com/jobs/view/2")
    _task("Cloud Engineer Associate", "Acme", "https://www.linkedin.com/jobs/view/3")
    mail = _mail(
        "LinkedIn <jobs-noreply@linkedin.com>",
        "Your application was sent to Acme",
        "Your application was sent to Acme for Senior Cloud Engineer.",
        T0 + 300,
    )
    out = apply_confirm.reconcile(PROFILE, imap_factory=lambda: FakeImap([mail]))
    assert out["confirmed"] == [senior]
    assert cloud not in out["confirmed"]


def test_apply_confirm_refuses_when_two_exact_titles_match_or_closed_role_dominates(gmail):
    open_short = _task("Cloud Engineer", "Acme", "https://www.linkedin.com/jobs/view/10")
    _task("Senior Cloud Engineer", "Acme", "https://www.linkedin.com/jobs/view/11", state="applied")
    _task("DevOps Engineer", "Acme", "https://www.linkedin.com/jobs/view/12")
    # Closed longer title dominates open shorter title -> open role must NOT confirm.
    mail_closed = _mail(
        "LinkedIn <jobs-noreply@linkedin.com>",
        "Your application was sent to Acme",
        "We received your application for Senior Cloud Engineer at Acme.",
        T0 + 300,
    )
    assert apply_confirm.reconcile(PROFILE, imap_factory=lambda: FakeImap([mail_closed]))["confirmed"] == []

    # Two distinct non-overlapping exact titles in one mail -> refuse to guess.
    mail_both = _mail(
        "LinkedIn <jobs-noreply@linkedin.com>",
        "Application received by Acme",
        "Thank you for applying to Acme: Cloud Engineer and DevOps Engineer.",
        T0 + 400,
    )
    assert apply_confirm.reconcile(PROFILE, imap_factory=lambda: FakeImap([mail_both]))["confirmed"] == []
    assert open_short not in apply_confirm.reconcile(PROFILE, imap_factory=lambda: FakeImap([mail_both]))["confirmed"]


def test_apply_confirm_refuses_short_title_fuzzy_tiebreak(gmail):
    _task("SRE", "Acme", "https://www.linkedin.com/jobs/view/21")
    _task("SDE", "Acme", "https://www.linkedin.com/jobs/view/22")
    mail = _mail(
        "LinkedIn <jobs-noreply@linkedin.com>",
        "Application sent to Acme",
        "Thank you for applying to Acme. Your SRE application (similar roles: SDE) was received.",
        T0 + 300,
    )
    assert apply_confirm.reconcile(PROFILE, imap_factory=lambda: FakeImap([mail]))["confirmed"] == []


@pytest.mark.parametrize("sender_domain", [
    "workablemail.com", "oraclecloud.com", "avature.net", "rippling.com",
    "sapsf.eu", "contactrh.com", "contacthr.com", "ripplehire.com",
])
def test_apply_confirm_new_ats_senders_require_company_name(gmail, sender_domain):
    jid = _task("Platform Engineer", "Globex", f"https://careers.globex.com/{sender_domain}", method="career")
    foreign = _mail(f"noreply@{sender_domain}", "Thank you for applying",
                    "We received your application for Platform Engineer at Umbrella.", T0 + 200)
    assert apply_confirm.reconcile(PROFILE, imap_factory=lambda: FakeImap([foreign]))["confirmed"] == []

    valid = _mail(f"noreply@{sender_domain}", "Thank you for applying",
                  "We received your application for Platform Engineer at Globex.", T0 + 300)
    assert apply_confirm.reconcile(PROFILE, imap_factory=lambda: FakeImap([valid]))["confirmed"] == [jid]


@pytest.mark.parametrize(("url", "expected"), [
    (
        "https://puma.wd502.myworkdayjobs.com/Jobs_at_Puma/job/Local-Office-Pune-Global-Function/Teamhead-Cloud-Native-Platform-Engineering_R42261/apply",
        "https://puma.wd502.myworkdayjobs.com/wday/cxs/puma/Jobs_at_Puma/job/Local-Office-Pune-Global-Function/Teamhead-Cloud-Native-Platform-Engineering_R42261",
    ),
    (
        "https://wd5.myworkdaysite.com/en-US/recruiting/acme/Careers/job/Remote/Cloud-Eng_R12345/apply/",
        "https://wd5.myworkdaysite.com/wday/cxs/acme/Careers/job/Remote/Cloud-Eng_R12345",
    ),
    (
        "https://puma.wd502.myworkdayjobs.com/Jobs_at_Puma/job/../evil_R42261/apply",
        None,
    ),
    (
        "https://puma.wd502.myworkdayjobs.com.evil.example/Jobs_at_Puma/job/Pune/Eng_R42261/apply",
        None,
    ),
])
def test_ats_preflight_workday_apply_suffix(url, expected):
    assert ats_preflight.endpoint(url) == expected


def test_ats_preflight_workday_posting_accepts_apply_suffix():
    url = "https://puma.wd502.myworkdayjobs.com/Jobs_at_Puma/job/Pune/Eng_R42261/apply"
    body = {"jobPostingInfo": {"title": "Cloud Eng", "jobReqId": "R42261", "externalPath": "/job/Pune/Eng_R42261"}}
    assert ats_preflight.workday_posting(url, body)["jobReqId"] == "R42261"


def test_new_ats_host_ownership_and_spoof_guards():
    assert career_resolve.ATS_HOST_RX.search("jpmorganchase.contacthr.com")
    assert career_resolve.ATS_HOST_RX.search("ltm.ripplehire.com")
    assert career_resolve.ATS_HOST_RX.search("career55.sapsf.eu")

    jp = "https://jpmorganchase.contacthr.com/154531790"
    assert selected_apply._NO_ENDPOINT_ATS_RX.match("jpmorganchase.contacthr.com")
    assert selected_apply._ats_tenant_owned(jp, "JPMorganChase", career_resolve)
    assert selected_apply._is_single_no_endpoint_posting(jp, career_resolve)
    assert not selected_apply._ats_tenant_owned("https://evil.contacthr.com/154531790", "JPMorganChase", career_resolve)

    ltm = "https://ltm.ripplehire.com/candidate/?token=XBsVY1cLCGHwVHTST0Xx&lang=en#detail/job/91"
    assert selected_apply._ats_tenant_owned(ltm, "LTM", career_resolve)
    # Opaque tenant slug must stay blocked rather than loosening ownership.
    ust = "https://usource.ripplehire.com/candidate/?token=8YxWjpwDhdL62DFYUIcQ&lang=en"
    assert not selected_apply._ats_tenant_owned(ust, "UST", career_resolve)

    sf = "https://career55.sapsf.eu/career?company=HCLPRD&career_ns=job_listing&career_job_req_id=205022"
    assert portals.detect(urlsplit(sf)) == "successfactors"
    assert portals.identity("successfactors", sf) == ("hclprd", "205022")
    assert not selected_apply._ats_tenant_owned(sf, "HCLTech", career_resolve)

    assert "sapsf.eu" in verify_mail.ATS_SENDERS["sapsf.eu"]
    assert "contacthr.com" in verify_mail.ATS_SENDERS["contactrh.com"]
    assert "ripplehire.com" in verify_mail.ATS_SENDERS["ripplehire.com"]


def test_blockers_detects_datadome_zero_size_iframe_and_stuck_diag_filters_counters():
    from conftest import launch_chromium

    gen = launch_chromium()
    browser = next(gen)
    page = browser.new_page()
    try:
        page.set_content(
            '<html><body>'
            '<iframe src="https://geo.captcha-delivery.com/captcha/?initialCid=x" width="0" height="0"></iframe>'
            '</body></html>'
        )
        res = page.evaluate(career_apply_js.BLOCKERS_JS)
        assert res["challenge"] is True

        page.set_content(
            '<html><body>'
            '<iframe hidden src="https://geo.captcha-delivery.com/captcha/?initialCid=x"></iframe>'
            '</body></html>'
        )
        assert page.evaluate(career_apply_js.BLOCKERS_JS)["challenge"] is False

        page.set_content(
            '<html><body>'
            '<iframe src="https://example.com/pixel" width="0" height="0" style="display:none"></iframe>'
            '<div aria-live="polite">4/100 4 of 100 characters</div>'
            '<div aria-live="polite">13/20</div>'
            '<div aria-live="polite">6 of 50 characters</div>'
            '<div role="alert">Enter a valid phone number</div>'
            '<form><input required value="ok"></form>'
            '</body></html>'
        )
        blk = page.evaluate(career_apply_js.BLOCKERS_JS)
        assert blk["challenge"] is False
        diag = career_apply_browser._stuck_diagnostics(page)
        assert diag["inline"] == "Enter a valid phone number"
    finally:
        page.close()
        next(gen, None)
