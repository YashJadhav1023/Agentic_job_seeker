"""Build 62 regression tests for verified live production failures:
1. Claranet #1985: selected_apply.py run as __main__ shares _DEADLINES / _OWNER_WAIT_USED with
   `from selected_apply import owner_wait` so interactive answers actually pause the 360 s job clock.
2. Koch #1978 (Avature): clicking Apply on a generic career page that redirects straight to a login
   wall clears submission_attempted so account_step runs instead of reporting form_unconfirmed.
3. Lloyds Workday #1986: make_human().cleared() does not auto-close login attention requests on
   /login URLs, verify-email screens, or passwordless email-only walls without a password field.
4. Decentro #1979: verify_mail accepts real Keka vendor sender domain kekamail.com.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

HUB = Path(__file__).resolve().parents[1] / "hub"
if str(HUB) not in sys.path:
    sys.path.insert(0, str(HUB))

import account_step  # noqa: E402
import attention  # noqa: E402
import career_apply_browser as cab  # noqa: E402
import verify_mail  # noqa: E402


def test_selected_apply_main_shares_owner_wait_clock(tmp_path):
    """When selected_apply.py runs as __main__, importing owner_wait must pause the same job_deadline."""
    script = f"""
import runpy, sys, time
sys.path.insert(0, {str(HUB)!r})
import selected_apply as sa_mod
sys.modules["__fake_sa__"] = sa_mod
# Simulate `python selected_apply.py`: __main__ registers itself under sys.modules["selected_apply"].
ns = {{}}
exec("import sys; sys.modules['selected_apply'] = sys.modules[__name__]", ns)
sa_mod.sys.modules["selected_apply"] = sa_mod
sa_mod._OWNER_WAIT_USED = 0.0
with sa_mod.job_deadline(0.25):
    from selected_apply import owner_wait
    with owner_wait():
        time.sleep(0.35)
print("OK")
"""
    proc = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=15)
    assert proc.returncode == 0 and "OK" in proc.stdout, proc.stdout + proc.stderr
    # Also verify the real selected_apply.py __main__ block registers sys.modules["selected_apply"].
    src = (HUB / "selected_apply.py").read_text(encoding="utf-8")
    assert 'sys.modules["selected_apply"] = sys.modules[__name__]' in src


def test_reset_login_attempt_only_clears_pre_form_career_login_walls(monkeypatch):
    monkeypatch.setattr(cab, "_body_text", lambda _p: "Please sign in to continue")
    res = {"status": "login", "filled": 0, "steps": 0, "submission_attempted": True}
    cab._reset_login_attempt(object(), "career", res, "Job details")
    assert res["submission_attempted"] is False

    # Never clear if fields were filled, steps advanced, board flow, or submission evidence appeared.
    for case in [
        ("career", {"status": "login", "filled": 2, "steps": 0, "submission_attempted": True}, "Job details"),
        ("career", {"status": "login", "filled": 0, "steps": 1, "submission_attempted": True}, "Job details"),
        ("naukri", {"status": "login", "filled": 0, "steps": 0, "submission_attempted": True}, "Job details"),
        ("career", {"status": "error", "filled": 0, "steps": 0, "submission_attempted": True}, "Job details"),
    ]:
        plat, r, before = case
        cab._reset_login_attempt(object(), plat, r, before)
        assert r["submission_attempted"] is True

    monkeypatch.setattr(cab, "_body_text", lambda _p: "Thank you for applying")
    res_ev = {"status": "login", "filled": 0, "steps": 0, "submission_attempted": True}
    cab._reset_login_attempt(object(), "career", res_ev, "Job details")
    assert res_ev["submission_attempted"] is True


def test_make_human_login_cleared_stays_false_on_verify_and_login_urls(monkeypatch):
    captured = {}
    monkeypatch.setattr(attention, "available", lambda _p: True)

    def fake_ask_and_wait(kind, site, url, reason, cleared, **kwargs):
        captured["cleared"] = cleared
        return False

    monkeypatch.setattr(attention, "ask_and_wait", fake_ask_and_wait)
    monkeypatch.setattr(account_step, "_email_only_scope", lambda _p: (None, [], None))

    class _Pg:
        def __init__(self, url):
            self.url = url

        def bring_to_front(self):
            pass

    state = {"challenge": False, "denied": False, "password": False, "body": ""}
    monkeypatch.setattr(cab, "_blockers", lambda _p: dict(state))
    human = cab.make_human({}, {"title": "SRE", "company": "lbg"})

    # 1. /login URL with no password field yet -> NOT cleared
    human(_Pg("https://lbg.wd3.myworkdayjobs.com/login"), "login", "needs login")
    assert captured["cleared"]() is False

    # 2. Verify-email screen with no password field -> NOT cleared
    state["body"] = "Verify your email. We sent a code to your inbox."
    human(_Pg("https://lbg.wd3.myworkdayjobs.com/apply"), "login", "needs login")
    assert captured["cleared"]() is False

    # 3. Passwordless email-only login wall -> NOT cleared
    state["body"] = ""
    monkeypatch.setattr(account_step, "_email_only_scope", lambda _p: (object(), [], object()))
    human(_Pg("https://lbg.wd3.myworkdayjobs.com/apply"), "login", "needs login")
    assert captured["cleared"]() is False

    # 4. Actually past the wall -> cleared
    monkeypatch.setattr(account_step, "_email_only_scope", lambda _p: (None, [], None))
    human(_Pg("https://lbg.wd3.myworkdayjobs.com/apply/form"), "login", "needs login")
    assert captured["cleared"]() is True


def test_verify_mail_accepts_kekamail_sender():
    got = verify_mail.extract(
        "Verification code",
        "Your verification code is 492817.",
        "decentro.keka.com",
        sender="Decentro Hiring team <no-reply@kekamail.com>",
    )
    assert got["code"] == "492817"
