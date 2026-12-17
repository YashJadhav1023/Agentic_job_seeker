"""Round 9b, Codex pass 3 (r9\\work\\codex-verify-3\\codex_last.txt): N1, N12, N13, N17 and N18.

N1  STOP turned on during an emailed-code wait stops the code from being typed and Submit from being pressed.
N12 a sign-up can never replace an account another lane confirmed after this lane looked.
N13 a code mail is bound by the complete employer name, and one platform has one open code challenge at a time.
N17 a lost tab close retires the long-lived lane context; the assisted retry closes extra tabs with a bound.
N18 design note (career_apply_browser._close_page): measured by r9\\fix\\R3-S-verify\\unload_probe.py.
"""
import threading
import time
import types
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import format_datetime
from types import SimpleNamespace

import pytest

import career_apply as ca
import career_apply_browser as cb
import core
import selected_apply

PROFILE_MAIL = {"hr_outreach": {"gmail_user": "me@example.com"}}
GH_HOST = "job-boards.greenhouse.io"


def _stop_on(tmp_path):
    (tmp_path / "data").mkdir(exist_ok=True)
    (tmp_path / "data" / "STOP").write_text("1")


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(cb, "ROOT", tmp_path)
    monkeypatch.setattr(ca, "ROOT", tmp_path)
    return tmp_path


# ---------------------------------------------------------------- N1
class _CodePage:
    """A Greenhouse 'Security code' step: eight one-character boxes and one Submit button."""
    url = f"https://{GH_HOST}/acme/jobs/1"

    def __init__(self):
        self.filled = []

    def evaluate(self, js):
        return [1] * 8

    def locator(self, sel):
        page = self

        class Boxes:
            def nth(self, i):
                return SimpleNamespace(fill=lambda ch, timeout=None: page.filled.append(ch))

            @property
            def first(self):
                return self.nth(0)
        return Boxes()


@pytest.fixture
def gh_submit(monkeypatch):
    clicks = []
    monkeypatch.setattr(cb, "_buttons", lambda page: [{"disabled": False, "tag": "button", "text": "Submit application"}])
    monkeypatch.setattr(cb, "_button_match", lambda b, rx: True)
    monkeypatch.setattr(cb, "_click_button", lambda page, b: clicks.append(b["text"]))
    return clicks


def test_n1_stop_during_the_greenhouse_mail_wait_presses_no_submit(root, gh_submit):
    from ats import greenhouse

    def mail(host, since):  # the owner turns STOP on while the bot waits; then the valid code arrives
        _stop_on(root)
        return {"code": "AB12CD34"}
    page = _CodePage()
    assert greenhouse.after_submit(page, page, code_source=mail) is False
    assert gh_submit == [] and page.filled == []


def test_n1_stop_during_the_app_code_answer_presses_no_submit(root, gh_submit):
    from ats import greenhouse

    def ask(host, url):
        _stop_on(root)
        return "AB12CD34"
    page = _CodePage()
    assert greenhouse.after_submit(page, page, code_source=lambda h, s: {}, ask_code=ask) is False
    assert gh_submit == [] and page.filled == []


def test_n1_without_stop_the_code_is_still_entered(root, gh_submit):
    from ats import greenhouse
    page = _CodePage()
    assert greenhouse.after_submit(page, page, code_source=lambda h, s: {"code": "AB12CD34"}) is True
    assert gh_submit == ["Submit application"] and "".join(page.filled) == "AB12CD34"


def _gh_mail(company, code, sent_at, msg_id):
    m = EmailMessage()
    m["From"] = "Greenhouse <no-reply@us.greenhouse-mail.io>"
    m["Subject"] = f"Security code for your application to {company}"
    m["Date"] = format_datetime(datetime.fromtimestamp(sent_at, timezone.utc))
    m["Message-ID"] = msg_id
    m.set_content(f"Copy and paste this code into the security code field on your application: # {code}")
    return m.as_bytes()


def _unbound_mail(code, sent_at, msg_id):
    m = EmailMessage()
    m["From"] = "no-reply@greenhouse-mail.io"
    m["Subject"] = "Your verification code"
    m["Date"] = format_datetime(datetime.fromtimestamp(sent_at, timezone.utc))
    m["Message-ID"] = msg_id
    m.set_content(f"Your verification code is {code}")
    return m.as_bytes()


class _Imap:
    def __init__(self, inbox, on_fetch=None):
        self.inbox, self.on_fetch = inbox, on_fetch

    def login(self, user, pw):
        pass

    def select(self, box, readonly=False):
        self.box = box
        return "OK", [b"1"]

    def search(self, charset, *criteria):
        n = len(self.inbox) if self.box == "INBOX" else 0
        return "OK", [" ".join(str(i + 1) for i in range(n)).encode()]

    def fetch(self, num, what):
        if self.on_fetch:
            self.on_fetch()
        return "OK", [(b"1", self.inbox[int(num) - 1])]

    def logout(self):
        pass


@pytest.fixture
def mail(monkeypatch):
    monkeypatch.setattr(core, "read_secret", lambda name: "pw")
    return time.time() - 5


def test_n1_the_mail_wait_returns_no_code_once_stop_is_on(mail, root):
    import verify_mail
    inbox = [_gh_mail("Acme", "AB12CD34", mail + 1, "<a@gh>")]
    got = verify_mail.wait_for(PROFILE_MAIL, GH_HOST, mail, timeout=0, company="Acme", sleep=lambda s: None,
                               imap_factory=lambda: _Imap(inbox, on_fetch=lambda: _stop_on(root)),
                               stop=cb._stop_requested)
    assert got == {}


def test_n1_the_mail_wait_stops_polling_at_stop(mail, root):
    import verify_mail
    polls = []

    def sleep(s):
        polls.append(s)
        _stop_on(root)
    got = verify_mail.wait_for(PROFILE_MAIL, GH_HOST, mail, timeout=180, company="Acme", sleep=sleep,
                               imap_factory=lambda: _Imap([]), stop=cb._stop_requested)
    assert got == {} and len(polls) == 1


class _VerifyPage:
    url = "https://careers.acme.example/verify"

    def __init__(self):
        self.visited = []

    def goto(self, url, **kw):
        self.visited.append(url)


@pytest.mark.parametrize("mail_result", [{"code": "123456", "link": None},
                                          {"code": None, "link": "https://careers.acme.example/verify?token=1"}])
def test_n1_account_verification_after_stop_types_no_code_and_follows_no_link(root, monkeypatch, mail_result):
    import account_step
    fields = [{"i": "a1", "type": "text", "name": "code", "id": "code", "ac": "", "label": "Verification code",
               "checked": False}]
    acted = []
    monkeypatch.setattr(account_step, "_scope", lambda page, want="password": (object(), fields))
    monkeypatch.setattr(account_step, "_fill", lambda sc, f, v: acted.append("fill"))
    monkeypatch.setattr(account_step, "_submit", lambda sc, rx: acted.append("submit") or True)
    monkeypatch.setattr(account_step, "_settle", lambda page: None)

    def wait_mail(host, since):
        _stop_on(root)
        return mail_result
    page = _VerifyPage()
    st = account_step._verify(page, "careers.acme.example", 0.0, lambda *a: "999999", wait_mail)
    assert st == "skipped" and acted == [] and page.visited == []


# A real Greenhouse form (test_ats_fillers' fixture) driven to its security-code step.
@pytest.fixture
def browser():
    from conftest import launch_chromium
    yield from launch_chromium()


def _run_gh(browser, F, tmp_path, dry=False, **kw):
    from test_ats_fillers import GH_JOB, GH_PAGE
    events = []
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    ctx.set_default_timeout(8000)

    def route(r):
        u = r.request.url
        if "/__event/" in u:
            events.append(u.rsplit("/__event/", 1)[1])
            return r.fulfill(status=204, body="")
        if u.startswith(GH_JOB):
            return r.fulfill(status=200, content_type="text/html", body=GH_PAGE)
        return r.abort()
    ctx.route("**/*", route)
    try:
        res = ca.apply_one(ctx, {"id": 3, "url": GH_JOB, "title": "DevOps Engineer", "company": "Acme"}, F, dry,
                           shot_dir=tmp_path / "shots", step_pause_ms=50, **kw)
    finally:
        ctx.close()
    return res, events


@pytest.fixture
def gh_F(tmp_path, monkeypatch, root):
    import notify
    from test_ats_fillers import PROFILE
    monkeypatch.setattr(cb, "CONFIRMATION_WAIT_MS", 1500)
    monkeypatch.setattr(core, "SECRETS", tmp_path / "secrets")
    monkeypatch.setattr(core, "load_profile", lambda: PROFILE)
    monkeypatch.setattr(notify, "telegram", lambda *a, **k: False)
    pdf = tmp_path / "resume.pdf"
    pdf.write_bytes(b"%PDF-1.4 test")
    p = dict(PROFILE)
    p["applicant"] = dict(PROFILE["applicant"], resume_path=str(pdf))
    return ca.facts(p, "Worked at Beta Corp on Kubernetes")


def test_n1_stop_in_the_mail_callback_of_a_live_greenhouse_form_sends_nothing_more(browser, gh_F, tmp_path):
    def wait_mail(host, since):
        _stop_on(tmp_path)
        return {"code": "AB12CD34"}
    res, events = _run_gh(browser, gh_F, tmp_path, wait_mail=wait_mail)
    assert events == ["code-requested"], (res, events)  # the first Submit only: no second Submit
    assert res["status"] == "unconfirmed" and "kill switch" in res["reason"] and not res.get("security_code")


def test_n13_greenhouse_holds_the_platform_challenge_from_before_submit_until_the_code_is_used(browser, gh_F, tmp_path):
    order = []

    @contextmanager
    def challenge(host):
        order.append(("lock", host))
        yield
        order.append(("unlock", host))

    def account(page):
        return "failed"
    account.wait_mail = lambda host, since: order.append(("mail", host)) or {"code": "AB12CD34"}
    account.mail_challenge = challenge
    res, events = _run_gh(browser, gh_F, tmp_path, account=account)
    assert res["status"] == "applied" and events == ["code-requested", "submitted"], (res, events)
    assert order == [("lock", GH_HOST), ("mail", GH_HOST), ("unlock", GH_HOST)]


def test_n13_a_busy_platform_challenge_stops_before_submit(browser, gh_F, tmp_path):
    @contextmanager
    def busy(host):
        raise TimeoutError("busy")
        yield  # pragma: no cover

    def account(page):
        return "failed"
    account.wait_mail = lambda host, since: {"code": "AB12CD34"}
    account.mail_challenge = busy
    res, events = _run_gh(browser, gh_F, tmp_path, account=account)
    assert events == [] and res["submission_attempted"] is False and res["reason_code"] == "mail_challenge_busy", res


# ---------------------------------------------------------------- N12
@pytest.fixture
def secrets_dir(tmp_path, monkeypatch):
    d = tmp_path / "secrets"
    d.mkdir(mode=0o700)
    monkeypatch.setattr(core, "SECRETS", d)
    return d


def test_n12_a_lane_that_looked_before_another_confirmed_cannot_replace_the_account(secrets_dir, monkeypatch):
    import site_accounts
    host = "careers.acme.example"
    monkeypatch.setattr(site_accounts, "_owner", lambda: "lane-a")
    pw_a = site_accounts.create(host, "me@example.com", pending=True)
    monkeypatch.setattr(site_accounts, "_owner", lambda: "lane-b")
    assert site_accounts.get(host) is None  # B looks while A is pending
    monkeypatch.setattr(site_accounts, "_owner", lambda: "lane-a")
    assert site_accounts.confirm(host) is True  # A confirms
    monkeypatch.setattr(site_accounts, "_owner", lambda: "lane-b")
    with pytest.raises(site_accounts.SignUpInProgress):  # B now tries to create
        site_accounts.create(host, "me@example.com", pending=True)
    assert site_accounts.get(host)["password"] == pw_a


def test_n12_only_the_owner_of_a_pending_claim_confirms_it(secrets_dir, monkeypatch):
    import json
    import site_accounts
    host = "careers.acme.example"
    monkeypatch.setattr(site_accounts, "_owner", lambda: "lane-a")
    site_accounts.create(host, "me@example.com", pending=True)
    data = json.loads(site_accounts._path().read_text())  # A's claim goes stale
    data[host]["created"] = (datetime.now(timezone.utc) - timedelta(minutes=site_accounts.PENDING_MINUTES + 1)).isoformat()
    site_accounts._path().write_text(json.dumps(data))
    monkeypatch.setattr(site_accounts, "_owner", lambda: "lane-b")
    pw_b = site_accounts.create(host, "me@example.com", pending=True)  # B replaces the stale claim
    monkeypatch.setattr(site_accounts, "_owner", lambda: "lane-a")
    assert site_accounts.confirm(host) is False and site_accounts.get(host) is None
    monkeypatch.setattr(site_accounts, "_owner", lambda: "lane-b")
    assert site_accounts.confirm(host) is True and site_accounts.get(host)["password"] == pw_b


def test_n12_a_lane_retrying_its_own_pending_sign_up_still_can(secrets_dir):
    import site_accounts
    host = "careers.acme.example"
    pw = site_accounts.create(host, "me@example.com", pending=True)
    pw2 = site_accounts.create(host, "me@example.com", simple=True, pending=True)
    assert site_accounts.confirm(host) is True and pw2 != pw and site_accounts.get(host)["password"] == pw2


# ---------------------------------------------------------------- N13
@pytest.mark.parametrize("company,subject,binding", [
    ("Alpha", "Security code for your application to Alpha Labs", "foreign"),
    ("Alpha Labs", "Security code for your application to Alpha", "foreign"),
    ("Alpha Labs Pvt. Ltd.", "Security code for your application to Alpha Labs Inc.", "bound"),
    ("alpha  labs", "Security code for your application to Alpha Labs", "bound"),
    ("Alpha", "Your verification code", "unbound"),
    ("", "Security code for your application to Alpha", "unbound"),
])
def test_n13_binding_compares_the_complete_employer_name(company, subject, binding):
    import verify_mail
    assert verify_mail._binding(subject, f"{subject}\nWelcome to Alpha Labs", company) == binding


@pytest.mark.parametrize("newest", ["Alpha Labs", "Alpha"])
def test_n13_overlapping_employer_names_each_get_their_own_code_in_either_arrival_order(mail, newest):
    import verify_mail
    codes = {"Alpha": "AAAA1111", "Alpha Labs": "LLLL2222"}
    older = "Alpha" if newest == "Alpha Labs" else "Alpha Labs"
    inbox = [_gh_mail(older, codes[older], mail + 1, f"<{older}@gh>"),
             _gh_mail(newest, codes[newest], mail + 2, f"<{newest}@gh>")]
    for company in ("Alpha", "Alpha Labs"):
        got = verify_mail.wait_for(PROFILE_MAIL, GH_HOST, mail, timeout=0, company=company,
                                   imap_factory=lambda: _Imap(inbox), sleep=lambda s: None)
        assert got["code"] == codes[company], company


def test_n13_one_open_challenge_per_platform_two_roles_at_one_employer(mail):
    """Two roles at one employer get the same subject: only the lane holding the platform challenge waits for a code."""
    import verify_mail
    holding, release = threading.Event(), threading.Event()
    got = {}

    def role_one():
        with verify_mail.challenge(GH_HOST):
            holding.set()
            inbox = [_gh_mail("Acme", "ROLE1111", mail + 1, "<r1@gh>")]
            got["one"] = verify_mail.wait_for(PROFILE_MAIL, GH_HOST, mail, timeout=0, company="Acme",
                                              imap_factory=lambda: _Imap(inbox), sleep=lambda s: None)
            release.wait(5)

    t = threading.Thread(target=role_one)
    t.start()
    assert holding.wait(5)
    try:
        with pytest.raises(TimeoutError):  # role two cannot trigger its code while role one's challenge is open
            with verify_mail.challenge("boards.greenhouse.io", timeout=0.2):
                pass
    finally:
        release.set()
        t.join(5)
    assert got["one"]["code"] == "ROLE1111"
    # Role one's used mail is listed as the newest: role two skips it and takes its own.
    inbox = [_gh_mail("Acme", "ROLE2222", mail + 2, "<r2@gh>"), _gh_mail("Acme", "ROLE1111", mail + 3, "<r1@gh>")]
    with verify_mail.challenge(GH_HOST, timeout=1):  # free again: role two takes the remaining code, not role one's
        two = verify_mail.wait_for(PROFILE_MAIL, GH_HOST, mail, timeout=0, company="Acme",
                                   imap_factory=lambda: _Imap(inbox), sleep=lambda s: None)
    assert two["code"] == "ROLE2222"


def test_n13_inside_its_challenge_a_lane_takes_an_unbound_code_and_others_do_not(mail):
    import verify_mail
    inbox = [_unbound_mail("551177", mail + 1, "<u1@gh>")]
    holding, release = threading.Event(), threading.Event()
    got = {}

    def holder():
        with verify_mail.challenge(GH_HOST):
            holding.set()
            release.wait(5)
            got["holder"] = verify_mail.wait_for(PROFILE_MAIL, GH_HOST, mail, timeout=0, company="Beta",
                                                 imap_factory=lambda: _Imap(inbox), sleep=lambda s: None)

    t = threading.Thread(target=holder)
    t.start()
    assert holding.wait(5)
    other = verify_mail.wait_for(PROFILE_MAIL, GH_HOST, mail, timeout=0, company="Gamma",
                                 imap_factory=lambda: _Imap(inbox), sleep=lambda s: None)
    release.set()
    t.join(5)
    assert other == {} and got["holder"]["code"] == "551177"


def test_n13_make_account_holds_the_challenge_around_the_account_step(monkeypatch):
    import account_step
    import verify_mail
    order = []

    @contextmanager
    def challenge(host, timeout=0):
        order.append(("lock", host))
        yield
        order.append(("unlock", host))
    monkeypatch.setattr(verify_mail, "challenge", challenge)
    monkeypatch.setattr(account_step, "run", lambda page, F, host, dry, **k: order.append(("run", host)) or "ok")
    acc = cb.make_account({}, {}, {"title": "SRE", "company": "Acme"})
    assert acc(SimpleNamespace(url="https://acme.wd5.myworkdayjobs.com/x")) == "ok"
    host = "acme.wd5.myworkdayjobs.com"
    assert order == [("lock", host), ("run", host), ("unlock", host)]
    assert acc.mail_challenge is challenge


# ---------------------------------------------------------------- N17
from test_r9b_page_close import _FakePage  # noqa: E402


def test_n17_close_page_reports_whether_the_tab_closed():
    assert cb._close_page(_FakePage()) is True
    assert cb._close_page(_FakePage(closed=True)) is True
    assert cb._close_page(_FakePage(lost=True)) is False


class _LaneCtx:
    def __init__(self):
        self.pages = [_FakePage()]  # the persistent context's own first tab
        self.closed = False

    def set_default_timeout(self, ms):
        pass

    set_default_navigation_timeout = set_default_timeout

    def close(self):
        self.closed = True


@pytest.fixture
def lane(monkeypatch, tmp_path):
    import ats_preflight
    import attention
    import browser_runtime
    import composer
    import form_qa
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(ats_preflight, "check", lambda url: {"state": "ok"})
    monkeypatch.setattr(attention, "available", lambda *a: False)
    monkeypatch.setattr(browser_runtime, "executable", lambda *a: "fixture-browser")
    monkeypatch.setattr(composer, "resume_text", lambda path: "")
    monkeypatch.setattr(ca, "facts", lambda *a: {})
    monkeypatch.setattr(form_qa, "answers", lambda **kw: {})
    monkeypatch.setattr(ca, "tailored_cover", lambda *a: "")
    monkeypatch.setattr(ca, "make_asker", lambda *a: None)
    monkeypatch.setattr(ca, "make_human", lambda *a: None)
    monkeypatch.setattr(ca, "make_account", lambda *a: None)
    monkeypatch.setattr(ca, "make_user_asker", lambda *a: None)
    contexts = []

    def launch(*a, **kw):
        contexts.append(_LaneCtx())
        return contexts[-1]
    ex = selected_apply.BrowserExecutor({"applicant": {}})
    ex.playwright = SimpleNamespace(chromium=SimpleNamespace(launch_persistent_context=launch))
    return ex, contexts


def test_n17_a_lost_close_retires_the_lane_context_so_tabs_never_pile_up(lane, monkeypatch):
    ex, contexts = lane
    widest = []

    def apply_one(ctx, job, F, dry, ask=None, **kw):
        ctx.pages.append(_FakePage(lost=True))  # this job's tab: its close is acknowledged and never done
        widest.append(len(ctx.pages))
        return {"status": "dry_filled", "submission_attempted": False}
    monkeypatch.setattr(ca, "apply_one", apply_one)
    for i in range(3):
        assert ex({"id": i, "url": f"https://careers.example.test/jobs/{i}"}, "career", True)["status"] == "dry_filled"
    assert len(contexts) == 3 and all(c.closed for c in contexts)  # each leaking context was retired
    assert widest == [2, 2, 2] and ex.context is None and ex.method is None


def test_n17_a_clean_job_keeps_the_lane_context(lane, monkeypatch):
    ex, contexts = lane

    def apply_one(ctx, job, F, dry, ask=None, **kw):
        tab = _FakePage()
        ctx.pages.append(tab)
        tab.close = lambda **k: ctx.pages.remove(tab) or setattr(tab, "closed", True)  # apply_one's own close
        tab.close(run_before_unload=True)
        return {"status": "dry_filled", "submission_attempted": False}
    monkeypatch.setattr(ca, "apply_one", apply_one)
    for i in range(2):
        ex({"id": i, "url": f"https://careers.example.test/jobs/{i}"}, "career", True)
    assert len(contexts) == 1 and not contexts[0].closed and ex.context is contexts[0]


def test_n17_assisted_retry_closes_extra_tabs_with_the_bound_and_never_twice(monkeypatch, tmp_path):
    import sys

    class PW:
        def __enter__(self):
            return object()

        def __exit__(self, *a):
            return False

    class StuckTab(_FakePage):
        def close(self, **kw):  # never leaves the context; a plain close() here would wait forever
            self.calls.append(("close", kw))
            if len([c for c in self.calls if c[0] == "close"]) > 3:
                raise RuntimeError("closed too often")

    stuck = StuckTab(lost=True)

    class Ctx:
        def __init__(self, mode):
            self.mode, self.pages = mode, [_FakePage()]

        def set_default_timeout(self, ms):
            pass

        set_default_navigation_timeout = set_default_timeout

        def close(self):
            pass

    class Browser:
        def new_context(self, **k):
            return Ctx("headless")

        def close(self):
            pass

    def apply_one(ctx, job, F, dry, ask=None, human=None, **k):
        if ctx.mode == "headless":
            return {"job_id": job["id"], "status": "captcha", "reason": "x", "submission_attempted": False}
        ctx.pages.append(stuck)
        return {"job_id": job["id"], "status": "applied", "submission_attempted": True, "submission_confirmed": True}

    monkeypatch.setitem(sys.modules, "playwright.sync_api", types.SimpleNamespace(sync_playwright=lambda: PW()))
    monkeypatch.setattr(ca, "ROOT", tmp_path)
    monkeypatch.setattr(ca, "apply_one", apply_one)
    monkeypatch.setattr(ca, "facts", lambda *a: {})
    monkeypatch.setattr(ca, "tailored_cover", lambda *a: "")
    monkeypatch.setattr(ca, "make_human", lambda profile, job: (lambda page, kind, reason: True))
    monkeypatch.setattr(ca, "make_account", lambda *a: None)
    monkeypatch.setattr(ca, "make_user_asker", lambda *a: None)
    out = ca.run_batch({}, [{"id": "c", "url": "https://jobs.b.example/2", "title": "SRE", "company": "B"}], False,
                       emit=lambda *a: None, pause=(0, 0), launch_fn=lambda p, headless=True: Browser(),
                       visible_fn=lambda p: Ctx("visible"))
    assert out[0]["status"] == "applied"
    assert stuck.calls == [("close", {"run_before_unload": True}), ("wait", "close", cb.CLOSE_WAIT_MS)]
