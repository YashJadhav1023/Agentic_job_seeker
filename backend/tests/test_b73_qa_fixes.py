"""Build 73 regression tests covering Mobile QA findings BUG-1, BUG-4, BUG-5, and BUG-6."""
from __future__ import annotations

import email
import sys
from email.message import EmailMessage
from pathlib import Path

HUB = Path(__file__).resolve().parent.parent / "hub"
if str(HUB) not in sys.path:
    sys.path.insert(0, str(HUB))

import contacts
import core
import email_scanner
import form_qa
import review_inbox


def test_non_employer_domains_and_directory_titles_blocked():
    for dom in ("esd.wa.gov", "lni.wa.gov", "phoenix.gov", "army.mil", "mit.edu", "ox.ac.uk", "ambitionbox.com", "sub.naukri.com"):
        assert contacts.is_non_employer_domain(dom), f"expected {dom} blocked"
    for dom in ("acmecloud.io", "infosys.com", "decentro.tech"):
        assert not contacts.is_non_employer_domain(dom), f"expected {dom} allowed"

    assert contacts.is_directory_company("Find Washington state employers")
    assert contacts.is_directory_company("Find a Self-Insured Employer")
    assert not contacts.is_directory_company("Westernacher Consulting")

    # Core eligibility filter must skip .gov / directory rows without relying on lead-finder.
    with core.db() as c:
        c.execute(
            "INSERT OR IGNORE INTO hr_contacts(email,name,role,company,domain,city,confidence,note,kind,status,found_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            ("jobs@esd.wa.gov", "", "HR", "Find Washington state employers", "esd.wa.gov", "", "high", "test", "hr_inbox", "new", core.now_iso()),
        )
    profile = {
        "hr_outreach": {
            "enabled": True,
            "min_confidence": "low",
            "one_email_per_company_days": 60,
            "gmail_user": "",
        }
    }
    diag = {"candidates": 0, "examined": 0, "eligible": 0, "excluded": {}}
    out = core.eligible_contacts(profile, 5, diag)
    assert all(r["domain"] != "esd.wa.gov" for r in out)
    assert diag["excluded"].get("non_recruiting", 0) >= 1


def test_email_scanner_ignores_aggregator_promotional_mail():
    msg = EmailMessage()
    msg["From"] = "AmbitionBox <reviews@ambitionbox.com>"
    msg["Subject"] = "You applied to Infosys - see what employees have to say!"
    msg.set_content("We would like to invite you to rate your interview experience.")
    parsed = email.message_from_bytes(msg.as_bytes())
    assert email_scanner.ignored_message(
        parsed, "reviews@ambitionbox.com", parsed["Subject"], "invite you to rate your interview"
    ) is True
    msg2 = EmailMessage()
    msg2["From"] = "Naukri.com <alerts@naukri.com>"
    msg2["Subject"] = "You have a new job in your inbox!"
    msg2.set_content("Your CTC match is ready.")
    parsed2 = email.message_from_bytes(msg2.as_bytes())
    assert email_scanner.ignored_message(
        parsed2, "alerts@naukri.com", parsed2["Subject"], "Your CTC match is ready."
    ) is True
    # Legitimate recruiter reply on a company domain is still allowed.
    msg3 = EmailMessage()
    msg3["From"] = "Priya Nair <priya@acmecloud.io>"
    msg3["Subject"] = "Re: Application for SRE"
    msg3.set_content("We would like to schedule a technical discussion.")
    parsed3 = email.message_from_bytes(msg3.as_bytes())
    assert email_scanner.ignored_message(
        parsed3, "priya@acmecloud.io", parsed3["Subject"], "We would like to schedule a technical discussion."
    ) is False


def test_review_inbox_check_sent_and_unsupported_control_stay_consistent():
    res_attempted = {"status": "unconfirmed", "reason_code": "unsupported_control", "submission_attempted": True}
    assert review_inbox._need_for("form_unconfirmed", res_attempted) == "check_sent"
    why = review_inbox._plain_reason("form_unconfirmed", res_attempted, [], "")
    assert "may have submitted" in why.lower()
    assert "check on the employer site" in why.lower()

    res_not_attempted = {"status": "unconfirmed", "reason_code": "unsupported_control", "submission_attempted": False}
    assert review_inbox._need_for("form_unconfirmed", res_not_attempted) == "error"


def test_form_qa_all_questions_for_display_includes_english_gloss():
    form_qa.remember("Imię i nazwisko*", "Asha Rao", "TQLO")
    raw = [r for r in form_qa.all_questions() if r["question"] == "Imię i nazwisko*"]
    assert raw and "original_question" not in raw[0]
    disp = [r for r in form_qa.all_questions_for_display() if r.get("original_question") == "Imię i nazwisko*"]
    assert disp
    assert "English · Full name" in disp[0]["question"]
    assert "Original · Imię i nazwisko*" in disp[0]["question"]
