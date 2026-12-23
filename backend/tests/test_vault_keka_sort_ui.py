"""PR #87: postal/pin answers, uncheck of declined non-consent checkboxes, hosted-ATS career routing,
newest-first job sort, concurrent notify channels and Telegram readiness in hub status."""
from __future__ import annotations

import copy
import json
import threading
import time
from pathlib import Path

import pytest

import career_apply_decide as cad
import career_resolve
import core
import form_qa
import notify
import selected_apply
import server
import server_apply
from test_r7_routes import linkedin_external, run_one
from test_selected_apply import add_job, candidate  # noqa: F401 - pytest fixture


# ---------------------------------------------------------------- form_qa

@pytest.mark.parametrize("question,company,expected", [
    ("What is your pin code?", "Acme Corp", ""),
    ("ZIP code", "Beta", ""),
    ("Postcode", "Gamma", ""),
    ("Eircode", "Delta", ""),
    ("What is your security PIN?", "Acme Corp", "acme corp"),
    ("Enter your ATM pin code", "Acme Corp", "acme corp"),
    ("Security pincode", "Acme Corp", "acme corp"),
    ("What is your ATM's pin code?", "Acme Corp", "acme corp"),
    ("Pin code for your bank account", "Acme Corp", "acme corp"),
    ("PIN code (OTP)", "Acme Corp", "acme corp"),
    ("Enter your security-pin code", "Acme Corp", "acme corp"),
    ("Enter your pin code | security pin", "Acme Corp", "acme corp"),
    ("What is your pin code | security pin", "Acme Corp", "acme corp"),
    ("How many years of relevant work experience do you have?", "Acme Corp", ""),
    ("Why is your pin code in this role location?", "Acme Corp", "acme corp"),
])
def test_scope_for(question, company, expected):
    assert form_qa.scope_for(question, company) == expected


def test_postal_answer_is_shared_across_companies():
    form_qa.remember("Postal code", "411067", "Acme")
    assert form_qa.answer_key("ZIP code") == "postal code"
    assert form_qa.answer_key("What is your pin code?") == "postal code"
    assert form_qa.answers("Beta")[form_qa.answer_key("What is your pin code?")] == "411067"


def test_security_pin_is_not_canonicalised_to_postal():
    for q in (
        "What is your security PIN?",
        "What is your ATM's pin code?",
        "Pin code for your bank account",
        "PIN code (OTP)",
        "Enter your security-pin code",
        "Enter your pin code | security pin",
        "Why is your pin code in this role location?",
    ):
        assert form_qa.answer_key(q) != "postal code", q


# ---------------------------------------------------------------- career_apply_decide

def _checkbox(label, required=True):
    return {"kind": "checkbox", "label": label, "name": "cb", "required": required, "checked": False}


JOB = {"company": "Acme", "title": "Engineer", "description": ""}


def _decide_saved_no(label):
    F = {"qa": {form_qa.answer_key(label): "No"}}
    return cad.decide(_checkbox(label), F, JOB)


def test_declined_non_consent_checkbox_is_unchecked():
    assert _decide_saved_no("$36,000 to $45,000 per year") == ("uncheck", None, "saved answer")


def test_declined_required_consent_checkbox_stays_unresolved():
    assert _decide_saved_no("I agree to the privacy policy") == (
        "unresolved", None, "saved answer declined this required consent")


# ---------------------------------------------------------------- selected_apply._ats_tenant_owned

@pytest.mark.parametrize("url,company,expected", [
    ("https://coditude.keka.com/careers/jobdetails/172989", "Coditude", True),
    ("https://ibmglobal.avature.net/careers/JobDetail/123", "IBM", True),
    ("https://agivant.zohorecruit.in/jobs/Careers/123", "Agivant", True),
    ("https://jobs.smartrecruiters.com/OtherCorp/123", "Smart Solutions", False),
    ("https://jobs.smartrecruiters.com/AcmeCorp/12345", "Acme Corp", True),
    ("https://other.bamboohr.com/careers/123", "Bamboo Ventures", False),
    ("https://coditude.keka.com/careers/jobdetails/172989", "Acme Corp", False),
    ("https://othertech.keka.com/careers/jobdetails/123", "Tech Solutions", False),
    ("https://performancemanager4.successfactors.com/sfcareer/jobreqcareer?jobId=1&company=Other", "Career Labs", False),
    ("https://samsung.keka.com/careers/jobdetails/123", "Sun Corp", False),
    ("https://othercorp.keka.com/acme/jobdetails/123", "Acme Corp", False),
    ("https://evil.keka.com/openings/123", "Open Corp", False),
])
def test_ats_tenant_owned(url, company, expected):
    assert selected_apply._ats_tenant_owned(url, company, career_resolve) is expected


@pytest.mark.parametrize("url,expected", [
    ("https://coditude.keka.com/careers/jobdetails/172989", True),
    ("https://coditude.keka.com/careers/", False),
    ("https://coditude.keka.com/careers/..", False),
    ("https://coditude.keka.com/careers/%2e%2e", False),
    ("https://jobs.smartrecruiters.com/Acme/", False),
    ("https://jobs.smartrecruiters.com/Acme", False),
    ("https://jobs.smartrecruiters.com/Acme/743999123456-sre", True),
    ("https://jobs.smartrecruiters.com/Acme/jobs", False),
])
def test_is_single_no_endpoint_posting(url, expected):
    assert selected_apply._is_single_no_endpoint_posting(url, career_resolve) is expected


# ---------------------------------------------------------------- selected_apply.run routing

def _route(candidate, link, company, verify=None):
    """Run a LinkedIn job whose explicit employer link is `link`; -> (career URLs entered, state, result, jobs row)."""
    seen = []

    def execute(job, method, dry):
        seen.append((method, job["url"]))
        if method == "linkedin":
            return linkedin_external(link)
        return {"status": "applied", "submission_attempted": True, "submission_confirmed": True}

    jid = add_job(company=company, title="Backend Engineer")
    state, result = run_one(candidate, jid, execute, dry=False)
    with core.db() as db:
        row = dict(db.execute("SELECT apply_url,resolve_note FROM jobs WHERE id=?", (jid,)).fetchone())
    return [u for m, u in seen if m == "career"], state, result, row


def _no_endpoint(monkeypatch, why="no_endpoint"):
    def fake(job, value, http=None, detail=None):
        if detail is not None:
            detail["why"] = why
        return ""
    monkeypatch.setattr(career_resolve, "verify_explicit_route", fake)


KEKA_POSTING = "https://coditude.keka.com/careers/jobdetails/172989"


def test_owned_no_endpoint_keka_posting_enters_career_runner(candidate, monkeypatch):
    _no_endpoint(monkeypatch)
    entered, state, _result, row = _route(candidate, KEKA_POSTING, "Coditude")
    assert entered == [KEKA_POSTING]
    assert state == "applied"
    assert row["apply_url"] == KEKA_POSTING
    assert "hosted ATS posting" in row["resolve_note"]


def test_owned_keka_posting_enters_career_runner_with_real_verifier(candidate):
    entered, _, _, row = _route(candidate, KEKA_POSTING, "Coditude")
    assert entered == [KEKA_POSTING]
    assert "hosted ATS posting" in row["resolve_note"]


def test_keka_careers_index_is_not_entered(candidate, monkeypatch):
    _no_endpoint(monkeypatch)
    entered, state, result, row = _route(candidate, "https://coditude.keka.com/careers/", "Coditude")
    assert entered == []
    assert state == "needs_review"
    assert "careers index" in result["fallback_reason"]
    assert not row["apply_url"]


def test_non_owned_keka_link_is_not_entered(candidate, monkeypatch):
    _no_endpoint(monkeypatch)
    entered, state, result, row = _route(candidate, KEKA_POSTING, "Acme Corp")
    assert entered == []
    assert state == "needs_review"
    assert result["fallback_reason"] == selected_apply._VERIFY_DETAIL_MESSAGES["no_endpoint"]
    assert not row["apply_url"]


def test_location_mismatch_has_readable_fallback_reason(candidate, monkeypatch):
    _no_endpoint(monkeypatch, "location_mismatch")
    entered, _, result, _ = _route(candidate, KEKA_POSTING, "Coditude")
    assert entered == []
    assert result["verify_detail"] == "location_mismatch"
    assert result["fallback_reason"] == selected_apply._VERIFY_DETAIL_MESSAGES["location_mismatch"]
    assert "was not verified or route is not eligible" not in result["fallback_reason"]


def test_non_https_or_other_port_no_endpoint_link_is_not_entered(candidate, monkeypatch):
    _no_endpoint(monkeypatch)
    entered, *_ = _route(candidate, "https://coditude.keka.com:8443/careers/jobdetails/172989", "Coditude")
    assert entered == []


# ---------------------------------------------------------------- server_apply.list_jobs

def _insert(title, score, found_at, updated_at="", posted=""):
    with core.db() as db:
        return db.execute(
            "INSERT INTO jobs(source,url,title,company,status,score,matched,found_at,posted,updated_at) "
            "VALUES('linkedin',?,?,'Co','scored',?,'[]',?,?,?)",
            (f"https://example.test/{title}", title, score, found_at, posted, updated_at)).lastrowid


def _titles(**args):
    return [j["title"] for j in server_apply.list_jobs(args)["jobs"]]


def test_list_jobs_exposes_timestamps():
    _insert("a", 50, "2026-01-02T00:00:00", "2026-01-03T00:00:00", "2d ago")
    job = server_apply.list_jobs({})["jobs"][0]
    assert job["found_at"] == "2026-01-02T00:00:00"
    assert job["posted"] == "2d ago"
    assert job["updated_at"] == "2026-01-03T00:00:00"


def test_list_jobs_newest_beats_higher_score():
    _insert("old-high", 99, "2026-01-01T00:00:00")
    _insert("new-low", 10, "2026-02-01T00:00:00")
    assert _titles(sort="newest") == ["new-low", "old-high"]


def test_list_jobs_default_is_score_then_id_desc():
    _insert("old-high", 99, "2026-01-01T00:00:00")
    _insert("new-low", 10, "2026-02-01T00:00:00")
    _insert("tie-first", 50, "2026-01-05T00:00:00")
    _insert("tie-second", 50, "2026-01-04T00:00:00")
    assert _titles() == ["old-high", "tie-second", "tie-first", "new-low"]


def test_list_jobs_newest_falls_back_to_updated_at():
    _insert("found", 10, "2026-01-15T00:00:00")
    _insert("updated-only-newer", 10, "", "2026-01-20T00:00:00")
    _insert("updated-only-older", 10, "", "2026-01-10T00:00:00")
    assert _titles(sort="newest") == ["updated-only-newer", "found", "updated-only-older"]


def test_list_jobs_newest_handles_mixed_timezone_offsets():
    # 10:00Z == 15:30+05:30, which is newer than 12:00+05:30 (06:30Z) despite smaller wall-clock string.
    _insert("earlier-ist", 10, "2026-01-15T12:00:00+05:30")
    _insert("later-utc", 10, "2026-01-15T10:00:00Z")
    assert _titles(sort="newest") == ["later-utc", "earlier-ist"]


# ---------------------------------------------------------------- notify

NTFY_PROFILE = {"notifications": {"ntfy_topic": "abcdefghijkl1234", "telegram_chat_id": "42"}}


def test_push_runs_channels_concurrently(monkeypatch):
    started = {"ntfy": threading.Event(), "fcm": threading.Event()}
    seen_by_telegram = []

    def ntfy(profile, title, text, click="", answer_action=None):
        started["ntfy"].set()
        return True

    def telegram(profile, text):
        # Passes only if ntfy and fcm already ran while this call was still in flight.
        seen_by_telegram.append(started["ntfy"].wait(0.5) and started["fcm"].wait(0.5))
        return True

    def fcm(title, text, kind="alert", job_id=""):
        started["fcm"].set()
        return True

    monkeypatch.setattr(notify, "ntfy", ntfy)
    monkeypatch.setattr(notify, "telegram", telegram)
    monkeypatch.setattr(notify, "fcm", fcm)
    t0 = time.monotonic()
    assert notify.push(NTFY_PROFILE, "t", "x") is True
    assert seen_by_telegram == [True]
    assert time.monotonic() - t0 < 1.5


def test_push_channels_wait_for_each_other_in_both_directions(monkeypatch):
    """Each of two channels waits for the other; sequential dispatch would time out the first one."""
    a, b = threading.Event(), threading.Event()
    got = {}

    def ntfy(profile, title, text, click="", answer_action=None):
        a.set()
        got["ntfy"] = b.wait(0.5)
        return True

    def telegram(profile, text):
        b.set()
        got["telegram"] = a.wait(0.5)
        return True

    monkeypatch.setattr(notify, "ntfy", ntfy)
    monkeypatch.setattr(notify, "telegram", telegram)
    assert notify.push(NTFY_PROFILE, "t", "x", skip=("fcm",)) is True
    assert got == {"ntfy": True, "telegram": True}


def test_push_sent_tracks_ready_channels_and_any_success(monkeypatch):
    monkeypatch.setattr(notify, "ntfy", lambda profile, title, text, click="", answer_action=None: True)
    monkeypatch.setattr(notify, "telegram", lambda profile, text: False)

    def boom(*a, **k):
        raise RuntimeError("fcm down")

    monkeypatch.setattr(notify, "fcm", boom)
    monkeypatch.setattr(notify, "ntfy_ready", lambda p: True)
    monkeypatch.setattr(notify, "telegram_ready", lambda p: True)  # ready but failed -> False
    monkeypatch.setattr(notify, "fcm_ready", lambda p=None: False)  # not configured -> not reported
    sent = {}
    assert notify.push(NTFY_PROFILE, "t", "x", sent=sent) is True
    assert sent == {"ntfy": True, "telegram": False}


def test_push_returns_false_when_every_channel_fails(monkeypatch):
    monkeypatch.setattr(notify, "ntfy", lambda *a, **k: False)
    monkeypatch.setattr(notify, "telegram", lambda *a, **k: False)
    monkeypatch.setattr(notify, "fcm", lambda *a, **k: False)
    assert notify.push(NTFY_PROFILE, "t", "x") is False


class _Resp:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return b'{"ok": true}'


def test_channel_http_timeouts_are_8_seconds(monkeypatch, tmp_path):
    timeouts = {}

    def fake_urlopen(req, timeout=None):
        timeouts[req.full_url.split("/")[2]] = timeout
        return _Resp()

    monkeypatch.setattr(notify.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(notify, "_token", lambda: "token")
    assert notify.ntfy(NTFY_PROFILE, "t", "x") is True
    assert notify.telegram(NTFY_PROFILE, "x") is True
    key = tmp_path / "key.json"
    key.write_text("{}")
    monkeypatch.setattr(notify, "_fcm_key_path", lambda: Path(key))
    monkeypatch.setattr(notify, "_fcm_tokens", lambda: ["device-token"])
    monkeypatch.setattr(notify, "_fcm_access_token", lambda p: ("proj", "access"))
    assert notify.fcm("t", "x") is True
    assert timeouts == {"ntfy.sh": 8, "api.telegram.org": 8, "fcm.googleapis.com": 8}


# ---------------------------------------------------------------- server.hub_status

def test_hub_status_reports_telegram_ready(monkeypatch, tmp_path):
    import os
    secrets = tmp_path / "secrets"
    secrets.mkdir(mode=0o700)
    monkeypatch.setattr(core, "SECRETS", secrets)
    for var in ("TELEGRAM_BOT_TOKEN",):
        monkeypatch.delenv(var, raising=False)
    token_file = secrets / "telegram_bot_token"
    token_file.write_text("123456:test-token-not-real", encoding="utf-8")
    os.chmod(token_file, 0o600)
    base = copy.deepcopy(core.load_profile())
    base.setdefault("notifications", {}).pop("telegram_chat_id", None)
    monkeypatch.setattr(core, "load_profile", lambda: copy.deepcopy(base))
    status = server.hub_status({})
    assert status["credentials"]["telegram_bot_token"] is True
    assert status["credentials"]["telegram_ready"] is False

    base["notifications"]["telegram_chat_id"] = "12345"
    status = server.hub_status({})
    assert status["credentials"]["telegram_ready"] is True
    assert "test-token-not-real" not in json.dumps(status)
