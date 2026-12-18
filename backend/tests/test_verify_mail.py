"""Verification code / link from a career site's sign-up email."""
import time
from email.message import EmailMessage
from email.utils import format_datetime
from datetime import datetime, timezone

import core
import verify_mail

PROFILE = {"hr_outreach": {"gmail_user": "me@example.com"}}


def test_code_from_workday_style_mail():
    got = verify_mail.extract("Verify your account", "Hello,\nYour verification code is 482913. It expires in 10 minutes.",
                              "acme.wd5.myworkdayjobs.com", sender="Workday <no-reply@myworkday.com>")
    assert got == {"code": "482913", "link": None}


def test_code_from_an_unrelated_sender_is_ignored():
    got = verify_mail.extract("Your OTP", "Your OTP for the transaction is 552211. Do not share it.", "careers.acme.com",
                              sender="HDFC Bank <alerts@hdfcbank.net>")
    assert got["code"] is None
    got = verify_mail.extract("Verify", "Your verification code is 552211", "careers.acme.com", sender="")
    assert got["code"] is None, "no sender and no company name: not provably this site's code"


def test_forged_display_name_and_generic_host_words_do_not_count():
    got = verify_mail.extract("Verify", "Your verification code is 4411", "careers.acme.com",
                              sender='"no-reply@acme.com" <x@evil.example>')
    assert got["code"] is None, "the address, not the display name, decides the sender"
    got = verify_mail.extract("Your Global OTP", "Your OTP is 4412", "global-services.example.com",
                              sender="alerts@hdfcbank.net")
    assert got["code"] is None, "a generic word from a hyphenated host is not a company name"
    got = verify_mail.extract("Acme Corp: verify your account", "Your verification code is 4413",
                              "acme-corp.wd1.myworkdayjobs.com", sender="noreply@sendgrid.example.org")
    assert got["code"] == "4413"


def test_code_from_the_site_or_naming_the_company_counts():
    assert verify_mail.extract("Verify", "Your verification code is 7781", "careers.acme.com",
                               sender="no-reply@mail.acme.com")["code"] == "7781"
    assert verify_mail.extract("Welcome to Acme Careers", "Your verification code is 7782", "acme.wd5.myworkdayjobs.com",
                               sender="noreply@sendgrid.example.org")["code"] == "7782"
    assert verify_mail.extract("Verify", "Your verification code is 7783", "acme.wd5.myworkdayjobs.com",
                               sender="noreply@sendgrid.example.org")["code"] is None


def test_link_from_greenhouse_style_mail():
    body = '<p>Confirm your email</p><a href="https://boards.greenhouse.io/verify?token=abc123">Verify</a>'
    got = verify_mail.extract("Confirm your email", body, "boards.greenhouse.io")
    assert got == {"code": None, "link": "https://boards.greenhouse.io/verify?token=abc123"}


def test_numbers_without_a_code_word_are_not_codes():
    got = verify_mail.extract("Your order", "Call us at 9876543210. Order number 55512345 was shipped.", "acme.com")
    assert got["code"] is None


def test_links_to_other_domains_are_ignored():
    got = verify_mail.extract("Verify", '<a href="https://evil.example.net/verify?token=x">Verify</a>', "careers.acme.com")
    assert got["link"] is None


def test_link_on_the_registrable_domain_is_accepted():
    got = verify_mail.extract("Activate", "Activate: https://login.acme.com/activate?t=9", "careers.acme.com")
    assert got["link"] == "https://login.acme.com/activate?t=9"


def _mail(subject, body, sent_at):
    m = EmailMessage()
    m["From"] = "no-reply@myworkday.com"
    m["Subject"] = subject
    m["Date"] = format_datetime(datetime.fromtimestamp(sent_at, timezone.utc))
    m.set_content(body)
    return m.as_bytes()


class FakeImap:
    def __init__(self, inbox, spam=()):
        self.boxes = {"INBOX": list(inbox), "[Gmail]/Spam": list(spam)}
        self.box = None

    def login(self, user, pw):
        self.user = user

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


def test_wait_for_finds_the_new_code(monkeypatch):
    monkeypatch.setattr(core, "read_secret", lambda name: "app pass word")
    since = time.time() - 5
    old = _mail("Verify", "Your verification code is 111111", since - 3600)
    new = _mail("Verify", "Your verification code is 482913", since + 2)
    got = verify_mail.wait_for(PROFILE, "acme.wd5.myworkdayjobs.com", since, imap_factory=lambda: FakeImap([old, new]),
                               sleep=lambda s: None)
    assert got == {"code": "482913", "link": None}


def test_wait_for_looks_in_spam(monkeypatch):
    monkeypatch.setattr(core, "read_secret", lambda name: "pw")
    since = time.time() - 5
    spam = _mail("Verify", "Your one-time code: 7731", since + 1)
    got = verify_mail.wait_for(PROFILE, "acme.wd5.myworkdayjobs.com", since, imap_factory=lambda: FakeImap([], [spam]),
                               sleep=lambda s: None)
    assert got["code"] == "7731"


def test_wait_for_without_gmail_password_returns_at_once(monkeypatch):
    monkeypatch.setattr(core, "read_secret", lambda name: "")
    calls = []
    got = verify_mail.wait_for(PROFILE, "acme.com", time.time(), imap_factory=lambda: calls.append(1), sleep=lambda s: None)
    assert got == {} and calls == []


def test_wait_for_times_out_with_empty_result(monkeypatch):
    monkeypatch.setattr(core, "read_secret", lambda name: "pw")
    clock = iter([0, 0, 50, 100, 200, 400])
    got = verify_mail.wait_for(PROFILE, "acme.com", time.time(), timeout=180, imap_factory=lambda: FakeImap([]),
                               sleep=lambda s: None, now=lambda: next(clock))
    assert got == {}


def test_wait_for_skips_another_senders_otp(monkeypatch):
    monkeypatch.setattr(core, "read_secret", lambda name: "pw")
    since = time.time() - 5
    bank = EmailMessage()
    bank["From"] = "alerts@hdfcbank.net"
    bank["Subject"] = "OTP"
    bank["Date"] = format_datetime(datetime.fromtimestamp(since + 3, timezone.utc))
    bank.set_content("Your OTP is 990011")
    site = _mail("Verify", "Your verification code is 482913", since + 1)
    got = verify_mail.wait_for(PROFILE, "acme.wd5.myworkdayjobs.com", since,
                               imap_factory=lambda: FakeImap([site, bank.as_bytes()]), sleep=lambda s: None)
    assert got == {"code": "482913", "link": None}


GH_SENDER = "Greenhouse <no-reply@us.greenhouse-mail.io>"
GH_BODY = ("<style>.x{color:#1a2b3c4d}</style><p>Copy and paste this code into the security code field on your "
           "application:</p><h1># Xr4tPq9L</h1>")


def test_greenhouse_security_code_is_letters_and_digits():
    got = verify_mail.extract("Security code for your application to Acme", GH_BODY, "job-boards.greenhouse.io",
                              sender=GH_SENDER)
    assert got["code"] == "Xr4tPq9L"  # not the 8-character CSS colour in the <style> block


def test_greenhouse_style_code_needs_its_subject_and_sender():
    assert verify_mail.extract("Your application", GH_BODY, "job-boards.greenhouse.io", sender=GH_SENDER)["code"] is None
    assert verify_mail.extract("Security code for your application to Acme", GH_BODY, "job-boards.greenhouse.io",
                               sender="Greenhouse <no-reply@evil.example.net>")["code"] is None


def test_binding_extra_companies_keeps_strict_n13_matching():
    subj = "Security code for your application to Madison Logic"
    body = f"{subj}\n# Xr4tPq9L"
    assert verify_mail._binding(subj, body, "madisonlogicinc") == "foreign"
    assert verify_mail._binding(subj, body, "madisonlogicinc", extra_companies=("Madison Logic",)) == "bound"
    assert verify_mail._binding(subj, body, "", extra_companies=("Madison Logic",)) == "bound"
    assert verify_mail._binding(subj, body, "madisonlogicinc", extra_companies=("",)) == "foreign"

    # N13 strictness: "Alpha" must never match "Alpha Labs", even when extra_companies is used.
    alpha_subj = "Security code for your application to Alpha Labs"
    assert verify_mail._binding(alpha_subj, f"{alpha_subj}\nWelcome to Alpha Labs", "Alpha") == "foreign"
    assert verify_mail._binding(
        alpha_subj, f"{alpha_subj}\nWelcome to Alpha Labs", "Alpha", extra_companies=("Alpha Inc.",)
    ) == "foreign"
    assert verify_mail._binding(
        "Security code for your application to Alpha", "Welcome to Alpha", "Alpha Labs"
    ) == "foreign"


def _gh_mail(company: str, code: str, sent_at: float, msg_id: str) -> bytes:
    m = EmailMessage()
    m["From"] = GH_SENDER
    m["Subject"] = f"Security code for your application to {company}"
    m["Date"] = format_datetime(datetime.fromtimestamp(sent_at, timezone.utc))
    m["Message-ID"] = msg_id
    m.set_content(f"Copy and paste this code: # {code}", subtype="plain")
    return m.as_bytes()


def test_wait_for_extra_companies_binds_greenhouse_code(monkeypatch):
    monkeypatch.setattr(core, "read_secret", lambda name: "pw")
    since = time.time() - 5
    madison = _gh_mail("Madison Logic", "ML12AB34", since + 1, "<madison@gh>")
    alpha_labs = _gh_mail("Alpha Labs", "AL99ZZ00", since + 2, "<alphalabs@gh>")

    got = verify_mail.wait_for(
        PROFILE,
        "job-boards.greenhouse.io",
        since,
        timeout=0,
        company="madisonlogicinc",
        extra_companies=("Madison Logic",),
        imap_factory=lambda: FakeImap([madison, alpha_labs]),
        sleep=lambda s: None,
    )
    assert got == {"code": "ML12AB34", "link": None}

    # "Alpha" still does NOT claim "Alpha Labs".
    assert verify_mail.wait_for(
        PROFILE,
        "job-boards.greenhouse.io",
        since,
        timeout=0,
        company="Alpha",
        imap_factory=lambda: FakeImap([alpha_labs]),
        sleep=lambda s: None,
    ) == {}


def test_make_account_resolves_greenhouse_board_name_for_slug_company(monkeypatch):
    from types import SimpleNamespace
    import requests
    import career_apply_browser

    monkeypatch.setattr(core, "read_secret", lambda name: "pw")
    since = time.time() - 5
    madison = _gh_mail("Madison Logic", "ML88XY77", since + 1, "<madison2@gh>")
    alpha_labs = _gh_mail("Alpha Labs", "AL77XY88", since + 2, "<alphalabs2@gh>")

    api_calls = []

    def fake_get(url, **kwargs):
        api_calls.append((url, kwargs.get("timeout")))
        if url == "https://boards-api.greenhouse.io/v1/boards/madisonlogicinc":
            return SimpleNamespace(status_code=200, json=lambda: {"name": "Madison Logic"})
        if url == "https://boards-api.greenhouse.io/v1/boards/alphalabs":
            return SimpleNamespace(status_code=200, json=lambda: {"name": "Alpha Labs"})
        return SimpleNamespace(status_code=404, json=lambda: {})

    monkeypatch.setattr(requests, "get", fake_get)
    monkeypatch.setattr(verify_mail.imaplib, "IMAP4_SSL", lambda *a, **k: FakeImap([madison, alpha_labs]))

    # 1. Existing DB row with company="madisonlogicinc" resolves board_name -> "Madison Logic" and binds mail.
    account = career_apply_browser.make_account(
        PROFILE,
        {},
        {
            "title": "DevOps Engineer",
            "company": "madisonlogicinc",
            "url": "https://job-boards.greenhouse.io/madisonlogicinc/jobs/4620042008",
        },
    )
    got = account.wait_mail("job-boards.greenhouse.io", since)
    assert got == {"code": "ML88XY77", "link": None}
    assert api_calls == [("https://boards-api.greenhouse.io/v1/boards/madisonlogicinc", 8)]
    assert core.kv_get("greenhouse:board_name:madisonlogicinc") == "Madison Logic"

    # 2. Cached KV hit + empty company on Greenhouse URL still binds "Madison Logic" without HTTP refetch.
    account_empty = career_apply_browser.make_account(
        PROFILE,
        {},
        {
            "title": "DevOps Engineer",
            "company": "",
            "url": "https://boards.greenhouse.io/madisonlogicinc/jobs/4620042008",
        },
    )
    madison2 = _gh_mail("Madison Logic", "ML55CC66", since + 3, "<madison3@gh>")
    monkeypatch.setattr(verify_mail.imaplib, "IMAP4_SSL", lambda *a, **k: FakeImap([madison2, alpha_labs]))
    assert account_empty.wait_mail("boards.greenhouse.io", since) == {"code": "ML55CC66", "link": None}
    assert len(api_calls) == 1

    # 3. Company "Alpha" on /alphalabs/ does NOT match slug and MUST NOT resolve or bind "Alpha Labs".
    account_alpha = career_apply_browser.make_account(
        PROFILE,
        {},
        {
            "title": "DevOps Engineer",
            "company": "Alpha",
            "url": "https://job-boards.greenhouse.io/alphalabs/jobs/123",
        },
    )
    monkeypatch.setattr(verify_mail.imaplib, "IMAP4_SSL", lambda *a, **k: FakeImap([alpha_labs]))
    orig_wait_for = verify_mail.wait_for
    monkeypatch.setattr(
        verify_mail,
        "wait_for",
        lambda *a, **kw: orig_wait_for(*a, **{**kw, "timeout": 0, "sleep": lambda s: None}),
    )
    assert account_alpha.wait_mail("job-boards.greenhouse.io", since) == {}
    assert len(api_calls) == 1
