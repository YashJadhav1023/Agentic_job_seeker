"""Build 72 regression tests: HTML-stub text/plain fallback, block-tag newlines, and recruitify.ai tenant isolation."""
from __future__ import annotations

import email
import sys
from email.message import EmailMessage
from pathlib import Path

HUB = Path(__file__).resolve().parent.parent / "hub"
if str(HUB) not in sys.path:
    sys.path.insert(0, str(HUB))

import apply_confirm as ac
import verify_mail as vm


def _make_recruitify_msg(company_line: str = "TQLO sp. z o.o.") -> email.message.Message:
    msg = EmailMessage()
    msg["From"] = "system@recruitify.ai"
    msg["Subject"] = "Thanks for filling up the questionnaire."
    msg.set_content("No html")
    msg.add_alternative(
        f"""
        <html><body>
          <style>.x{{color:red}}</style>
          <p>Hello Candidate</p>
          <p>Thanks for applying. Your application is being processed.</p>
          <p>Position: Site Reliability Engineer</p>
          <p>Accepted consents:</p>
          <ul><li>Zgadzam się na przetwarzanie moich danych osobowych przez {company_line} w celu realizacji procesu rekrutacji.</li></ul>
        </body></html>
        """,
        subtype="html",
    )
    return email.message_from_bytes(msg.as_bytes())


def test_verify_mail_body_falls_back_past_no_html_stub():
    body = vm._body(_make_recruitify_msg())
    assert "Thanks for applying." in body
    assert "Position: Site Reliability Engineer" in body
    assert body.strip() != "No html"


def test_verify_mail_body_keeps_real_plain_text():
    msg = EmailMessage()
    msg.set_content(
        "Thank you for applying to Acme Corp for the Site Reliability Engineer role. "
        "We have received your application and our recruiting team will review it shortly."
    )
    msg.add_alternative("<html><body><p>HTML copy</p></body></html>", subtype="html")
    body = vm._body(email.message_from_bytes(msg.as_bytes()))
    assert "Thank you for applying to Acme Corp" in body
    assert "<html>" not in body


def test_apply_confirm_matches_recruitify_html_and_isolates_other_companies():
    raw = _make_recruitify_msg("TQLO sp. z o.o.")
    mail = {
        "message_id": "<m1@recruitify.ai>",
        "sent_at": 1798476512.0,
        "sender": "system@recruitify.ai",
        "subject": "Thanks for filling up the questionnaire.",
        "body": vm._body(raw),
    }
    tqlo = {
        "task_id": 2033,
        "job_id": 1306,
        "state": "form_unconfirmed",
        "method": "career",
        "target_url": "https://tqlo.recruitify.ai/job/85ff23e5-ba77-40c1-9635-8d5665ab5b3a",
        "title": "Site Reliability Engineer",
        "company": "TQLO",
        "attempt_at": 1798476505.0,
        "open": True,
        "sites": set(),  # recruitify.ai is in ATS_HOSTS so matching must require naming the employer
    }
    other = {
        **tqlo,
        "task_id": 9999,
        "job_id": 9999,
        "company": "OtherCorp",
        "target_url": "https://othercorp.recruitify.ai/job/1234",
    }
    assert "recruitify.ai" in ac.ATS_SENDERS
    assert "recruitify.ai" in ac.ATS_HOSTS
    assert ac._pick([tqlo], mail) is tqlo
    assert ac._pick([other], mail) is None
    assert ac._pick([tqlo, other], mail) is tqlo
