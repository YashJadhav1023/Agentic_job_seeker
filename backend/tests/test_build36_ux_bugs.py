"""Build 36 UX bugs: platform cooldown scope, privacy-notice consent, GET /today, plain-English posts runs."""
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hub"))
TOKEN = "t" * 40
os.environ["JOBHUB_API_TOKEN"] = TOKEN

from fastapi.testclient import TestClient  # noqa: E402

import api  # noqa: E402
import autopilot  # noqa: E402
import career_apply_decide as decide_mod  # noqa: E402
import core  # noqa: E402
import form_qa  # noqa: E402
import post_scanner  # noqa: E402
import selected_apply  # noqa: E402
from career_apply_fields import intent  # noqa: E402

H = {"Authorization": f"Bearer {TOKEN}"}


# ------------------------------------------------------------------ Bug 6
def _lane(monkeypatch, outcomes):
    now = core.now_iso()
    with core.db() as db:
        db.execute("INSERT INTO jobs(id,source,ext_id,url,apply_url,title,company,location,score,status,reason,found_at,updated_at)"
                   " VALUES(859,'linkedin','859','https://www.linkedin.com/jobs/view/4500000859','','SRE','SAP','Pune',80,"
                   "'scored','',?,?)", (now, now))
    blocked = []
    monkeypatch.setattr("session_check.gate", lambda *a, **kw: True)
    monkeypatch.setattr(selected_apply, "job_ineligible_reason", lambda *a, **kw: ("", {}))
    monkeypatch.setattr(selected_apply, "enqueue", lambda profile, ids, dry, **kw: {
        "run_id": "r1", "jobs": len(ids), "routes": [{"job_id": i} for i in ids]})
    monkeypatch.setattr(core, "run_status", lambda rid, tail=40: {"running": False, "queued": False, "state": "ok",
                                                                   "application_outcomes": outcomes})
    monkeypatch.setattr(autopilot, "block_platform", lambda name, hours, reason: blocked.append(name))
    monkeypatch.setattr(autopilot, "platform_blocked", lambda name: "")
    return blocked


def test_career_fallback_403_does_not_pause_linkedin(monkeypatch):
    blocked = _lane(monkeypatch, [{"status": "failed", "application_method": "career", "fallback_from": "linkedin",
                                   "reason_code": "access_denied", "reason": "HTTP 403"}])
    out = autopilot.apply_platform({}, autopilot.cfg({}), "linkedin", False)
    assert blocked == [] and out["restriction"] == ""


@pytest.mark.parametrize("item", [
    {"status": "failed", "application_method": "linkedin", "reason_code": "access_denied", "reason": "HTTP 403"},
    {"status": "captcha", "application_method": "linkedin"},
    {"status": "login", "reason": "login"},
])
def test_genuine_linkedin_restriction_still_pauses_linkedin(monkeypatch, item):
    blocked = _lane(monkeypatch, [item])
    out = autopilot.apply_platform({}, autopilot.cfg({}), "linkedin", False)
    assert blocked == ["linkedin"] and out["restriction"]


# ------------------------------------------------------------------ Bug 2
PRIVACY = "You declare that you have read and agree to the privacy notice of Devoteam.*"


def test_privacy_notice_is_consent_not_notice_period():
    for kind in ("checkbox", "select", "radio"):
        assert intent({"kind": kind, "label": PRIVACY}) == "consent"
    assert intent({"kind": "select", "label": "Do you agree to the privacy notice?"}) == "consent"


@pytest.mark.parametrize("label", ["Notice period (days)", "How soon can you join?", "Serving notice?"])
def test_notice_period_questions_stay_notice(label):
    assert intent({"kind": "text", "label": label}) == "notice"


@pytest.mark.parametrize("d,expected", [
    ({"kind": "checkbox"}, ("check", None, "saved consent")),
    ({"kind": "radio", "options": [{"text": "Yes"}, {"text": "No"}]}, ("choose", 0, "saved answer")),
    ({"kind": "select", "options": [{"text": "Select an option", "placeholder": True}, {"text": "Yes"}, {"text": "No"}]},
     ("select", 1, "saved answer")),
])
def test_saved_yes_answers_privacy_notice(d, expected):
    F = {"qa": {form_qa.answer_key(PRIVACY): "Yes"}}
    field = {"label": PRIVACY, "required": True, **d}
    assert decide_mod.decide(field, F, {"company": "Devoteam"}) == expected


# ------------------------------------------------------------------ Bug 3
@pytest.fixture
def client():
    return TestClient(api.create_app())


def _seed_today():
    now = datetime.now(timezone.utc).astimezone()
    today, yday = now.isoformat(timespec="seconds"), (now - timedelta(days=1, hours=1)).isoformat(timespec="seconds")
    with core.db() as c:
        for i, (status, at) in enumerate([("applied", today), ("applied", yday), ("failed", today)]):
            c.execute("INSERT INTO applications(platform,title,company,location,url,status,at) VALUES(?,?,?,?,?,?,?)",
                      ("linkedin", f"T{i}", "Acme", "Pune", f"https://x.test/{i}?token=SECRET{i}", status, at))
        for i, (res, at) in enumerate([("sent", today), ("sent", yday), ("failed", today)]):
            c.execute("INSERT INTO emails_sent(to_email,domain,subject,sent_at,result) VALUES(?,?,?,?,?)",
                      (f"hr{i}@acme.test", "acme.test", f"Hi {i}", at, res))


def test_today_requires_auth(client):
    assert client.get("/api/v1/today").status_code == 401


def test_today_lists_only_todays_confirmed_rows(client):
    _seed_today()
    body = client.get("/api/v1/today", headers=H).json()
    assert body["date"] == core.start_of_today_iso()[:10]
    assert body["applications_count"] == core.applied_today() == 1
    assert [a["title"] for a in body["applications"]] == ["T0"]
    assert "SECRET0" not in json.dumps(body) and "<redacted>" in body["applications"][0]["url"]
    assert body["emails_count"] == core.sent_today() == 1
    assert [e["to_email"] for e in body["emails_sent"]] == ["hr0@acme.test"]
    assert body["emails_sent"][0]["result"] == "sent"


def test_today_limit_caps_rows_not_counts():
    _seed_today()
    now = core.now_iso()
    with core.db() as c:
        for i in range(3):
            c.execute("INSERT INTO emails_sent(to_email,domain,subject,sent_at,result) VALUES(?,?,?,?,?)",
                      (f"x{i}@a.test", "a.test", "s", now, "sent"))
    out = core.today_activity(limit=2)
    assert out["emails_count"] == 4 and len(out["emails_sent"]) == 2


# ------------------------------------------------------------------ Bug 4
LOG_ZERO = """[hiring SRE London] 3 posts, 3 not seen before
[hiring SRE] 3 posts, 2 not seen before
DONE: {"analysed": 5, "matched": 0, "new_hr_emails": 0, "leads": 0, "alerts_sent": 0, "by": ["llm:openai"]}
AUTO-APPLY {"dry_run": false}
"""
LOG_MATCHED = """[hiring SRE] 4 posts, 4 not seen before
DONE: {"analysed": 4, "matched": 2, "new_hr_emails": 1, "leads": 2, "alerts_sent": 1, "by": ["rules"]}
[auto-apply] 1 post links -> run-9
AUTO-APPLY {"dry_run": true, "jobs": {"run_id": "run-9"}, "emails": {"dry_run": true}}
"""


def _log(tmp_path, text):
    p = tmp_path / "posts-20261223-211341-b8bf.log"
    p.write_text(text, encoding="utf-8")
    return str(p)


def test_posts_log_without_matches(tmp_path):
    notes = core._details_from_posts_log(_log(tmp_path, LOG_ZERO))["phase_notes"]
    assert notes[0] == "Scanned 6 posts (5 new) across 2 queries"
    assert notes[1].startswith("Matched 0 posts") and "0 HR emails" in notes[1]
    assert notes[2] == "Auto-apply mode: Live (no matching links or emails to send)"


def test_posts_log_with_matches_and_auto_apply(tmp_path):
    notes = core._details_from_posts_log(_log(tmp_path, LOG_MATCHED))["phase_notes"]
    assert notes[0] == "Scanned 4 posts (4 new) across 1 queries"
    assert "Matched 2 posts" in notes[1] and "1 HR emails" in notes[1]
    assert notes[2].startswith("Auto-apply mode: Dry run") and "run-9" in notes[2]


def test_posts_log_unusable_returns_none(tmp_path):
    assert core._details_from_posts_log(_log(tmp_path, "nothing\n")) is None
    assert core._details_from_posts_log(str(tmp_path / "missing.log")) is None


def _posts_run(tmp_path, rid="p1"):
    log = _log(tmp_path, LOG_ZERO)
    Path(log + ".exit").write_text("0\n")
    with core.db() as c:
        c.execute("INSERT INTO runs(id,kind,args,started,log,pid,dry_run) VALUES(?,?,?,?,?,?,?)",
                  (rid, "posts", "{}", core.now_iso(), log, 0, 0))
    return rid


def test_run_status_posts_without_kv_summary_gets_details(tmp_path):
    st = core.run_status(_posts_run(tmp_path), 400)
    assert st["outcome_summary"]["details"]["phase_notes"][0].startswith("Scanned 6 posts")
    assert "outcome_summary" not in core.run_status("p1", 3)


def test_run_status_posts_with_kv_summary_keeps_counts_and_adds_details(tmp_path):
    rid = _posts_run(tmp_path)
    core.kv_set("run_summary:" + rid, {"emails_sent": 0})
    s = core.run_status(rid, 400)["outcome_summary"]
    assert s["emails_sent"] == 0 and s["details"]["phase_notes"]


def test_sanitize_keeps_post_findings_and_redacts():
    raw = {"phase_notes": ["ok"], "post_findings": [
        {"role": "SRE", "company": "Acme", "author": "A", "location": "Pune", "emails": ["a@b.test"] * 8,
         "links": ["https://x.test/j?token=SECRET1&a=1"] * 5, "apply_channel": "both", "apply_status": "queued", "junk": 1}]
        + [{"role": f"r{i}"} for i in range(40)]}
    out = core._sanitize_run_details(raw)
    f = out["post_findings"]
    assert len(f) == 30 and f[0]["role"] == "SRE" and "junk" not in f[0]
    assert len(f[0]["emails"]) == 5 and len(f[0]["links"]) == 3
    assert "SECRET1" not in json.dumps(out)
    assert len(json.dumps(out).encode()) <= core._DETAILS_MAX_BYTES
    assert "post_findings" not in core._sanitize_run_details({"phase_notes": []})


def test_build_post_details_channels():
    leads = [{"role": "A", "links": ["https://j.test/1"], "emails": ["h@x.test"]},
             {"role": "B", "links": [], "emails": ["h@x.test"]},
             {"role": "C", "links": ["https://j.test/3"], "emails": []},
             {"role": "D", "links": [], "emails": []}]
    summary = {"analysed": 4, "matched": 4, "new_hr_emails": 1, "leads": 3, "alerts_sent": 0}
    stats = {"queries": 2, "posts": 6, "new": 5}
    d = post_scanner.build_post_details(
        summary, leads, {"dry_run": False, "jobs": {"run_id": "r"}, "emails": {"sent": 1}}, stats
    )
    assert [f["apply_channel"] for f in d["post_findings"]] == ["both", "email", "link", "none"]
    assert [f["apply_status"] for f in d["post_findings"]] == ["queued", "email_queued", "queued", "no_link"]
    assert d["phase_notes"][0] == "Scanned 6 posts (5 new) across 2 queries"
    dry = post_scanner.build_post_details(summary, leads[:1], {"dry_run": True}, stats)
    assert dry["post_findings"][0]["apply_status"] == "dry_run"
    assert post_scanner.build_post_details(summary, leads[:1], None, stats)["post_findings"][0]["apply_status"] == "not_requested"
    assert core._sanitize_run_details(d)["post_findings"][0]["apply_channel"] == "both"


def test_build_post_details_errors_cap_and_http_only():
    leads = [{"role": f"L{i}", "links": [f"https://j.test/{i}"], "emails": []} for i in range(12)]
    leads.append({"role": "HTTP", "links": ["http://insecure.test/1"], "emails": []})
    leads.append({"role": "MAIL", "links": [], "emails": ["h@x.test"]})
    summary = {"analysed": 14, "matched": 14, "new_hr_emails": 1, "leads": 14, "alerts_sent": 0}
    stats = {"queries": 1, "posts": 14, "new": 14}
    d = post_scanner.build_post_details(
        summary, leads, {"dry_run": False, "jobs": {"run_id": "r"}, "emails": {"error": "paused"}}, stats
    )
    statuses = {f["role"]: (f["apply_channel"], f["apply_status"]) for f in d["post_findings"]}
    assert statuses["L0"] == ("link", "queued")
    assert statuses["L9"] == ("link", "queued")
    assert statuses["L10"] == ("link", "needs_review")  # past auto_apply ids[:10] cap
    assert statuses["HTTP"] == ("none", "no_link")  # non-HTTPS excluded
    assert statuses["MAIL"] == ("email", "needs_review")  # email error reported honestly


def test_sanitize_oversized_without_post_findings_does_not_keyerror():
    big = "\u0905" * 1000
    raw = {"phase_notes": [big] * 10, "discovered_jobs": [{"title": big}]}
    out = core._sanitize_run_details(raw)
    assert out is None or "post_findings" not in out


@pytest.mark.parametrize("label", [
    "I agree to the privacy notice. What is your notice period?",
    "Per our privacy notice, what is your notice period (days)?",
    "Per our cookie notice, what is your notice period?",
])
def test_mixed_legal_notice_and_notice_period_stays_notice(label):
    assert intent({"kind": "text", "label": label}) == "notice"
    assert intent({"kind": "select", "label": label}) == "notice"


def test_run_status_skips_posts_log_fallback_while_running(tmp_path, monkeypatch):
    log = _log(tmp_path, "[hiring SRE] 10 posts, 8 not seen before\n")
    with core.db() as c:
        c.execute("INSERT INTO runs(id,kind,args,started,log,pid,dry_run) VALUES(?,?,?,?,?,?,?)",
                  ("p-live", "posts", "{}", core.now_iso(), log, 12345, 0))
    monkeypatch.setattr(core, "_check_alive", lambda pid, path: True)
    st = core.run_status("p-live", 400)
    assert st["running"] is True
    assert "outcome_summary" not in st
