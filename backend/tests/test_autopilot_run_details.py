"""Autopilot run details: which jobs were found, which emails were sent, why counts were zero."""
import json
import os
import uuid
from pathlib import Path

import pytest

import autopilot  # noqa: E402
import core  # noqa: E402

COUNTERS = ("emails_sent", "drafts", "applications_submitted", "applications_needing_review",
            "applications_retryable", "applications_closed", "applications_cancelled", "previewed")


def _zero_summary(held=30):
    return {
        "dry_run": False, "platforms": ["linkedin"],
        "discovered": {"linkedin": 1},
        "discovered_jobs": [{"job_id": 7, "title": "SRE", "company": "Acme", "location": "Pune", "source": "linkedin",
                             "score": 0.0, "status": "skip", "reason": "score 0.0 < 60"}],
        "scoring": {"scored": 0, "skipped": 1},
        "platform_apply": [{"platform": "linkedin", "skipped": "No ranked postings are ready for this platform.",
                            "held_jobs": [{"job_id": i, "title": f"T{i}", "company": f"C{i}", "platform": "linkedin",
                                           "reason": "resume upload refused"} for i in range(held)]}],
        "career_apply": {"skipped": "no eligible company-page jobs"},
        "email": {"emailed": 0, "dry_drafts": [], "no_contact": 27, "deferred": 156, "skipped_dupe": 0, "lookups": 24,
                  "reasons": {"deferred:lookup_cap": 156, "no_contact:no_candidates": 27}, "jobs": [], "sent_emails": []},
        "held_jobs": [{"job_id": i, "title": f"T{i}", "company": f"C{i}", "platform": "linkedin",
                       "reason": "resume upload refused"} for i in range(held)],
    }


def test_outcome_summary_keeps_counters_and_adds_details():
    out = autopilot.outcome_summary(_zero_summary())
    assert all(out[k] == 0 for k in COUNTERS)
    assert len(out["held_jobs"]) == 30
    d = out["details"]
    assert d["discovered_counts"] == {"linkedin": 1}
    assert d["discovered_jobs"][0]["status"] == "skip"
    assert d["scoring"] == {"scored": 0, "skipped": 1}
    assert d["sent_emails"] == []
    assert d["email_lookup"]["lookups"] == 24 and d["email_lookup"]["no_contact"] == 27
    assert d["email_lookup"]["deferred"] == 156
    assert d["email_lookup"]["reasons"]["deferred:lookup_cap"] == 156
    assert d["held_count"] == 30 and len(d["held_jobs"]) == 30
    notes = d["phase_notes"]
    assert "Discovery: 1 new job found (0 scored, 1 skipped)." in notes
    assert "LinkedIn: No ranked postings are ready for this platform (30 held)." in notes
    assert "Career sites: no eligible company-page jobs." in notes
    assert "Email: 24 lookups \u00b7 27 no verified contact \u00b7 156 deferred by lookup cap." in notes
    assert all(len(n) <= 200 for n in notes)
    assert "@" not in json.dumps(d["email_lookup"])


def test_outcome_summary_applications_items_and_dry_hides_sent_emails():
    s = _zero_summary(0)
    s["platform_apply"] = [{"platform": "naukri", "application_outcomes": [
        {"job_id": 3, "title": "Dev", "company": "X", "state": "needs_review", "status": "unresolved", "reason": "why"}]}]
    s["email"]["sent_emails"] = [{"job_id": 1, "company": "A", "title": "B", "to_email": "hr@a.com", "subject": "S"}]
    s["dry_run"] = True
    d = autopilot.outcome_summary(s)["details"]
    assert d["sent_emails"] == []
    assert d["applications_items"][0]["platform"] == "naukri"
    assert d["applications_items"][0]["state"] == "needs_review"
    s["dry_run"] = False
    s["email"]["emailed"] = 1
    out = autopilot.outcome_summary(s)
    assert out["emails_sent"] == 1
    assert out["details"]["sent_emails"] == [
        {"job_id": 1, "company": "A", "title": "B", "to_email": "hr@a.com", "subject": "S"}]


# ---------------------------------------------------------------- email_phase records only real sends
@pytest.fixture
def mail_env(tmp_path, monkeypatch):
    src = (Path(__file__).resolve().parent.parent / "profile.example.yaml").read_text()
    src = src.replace("/app/data/resume.pdf", str(tmp_path / "resume.pdf"))
    f = tmp_path / "profile.yaml"
    f.write_text(src)
    (tmp_path / "resume.pdf").write_bytes(b"%PDF-1.4 test")
    monkeypatch.setattr(core, "PROFILE_PATH", f)
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    p = core.load_profile()
    autopilot.save_job({"source": "x", "ext_id": "", "url": "https://c.example/1", "title": "DevOps", "company": "Co1",
                        "location": "Pune", "posted": "", "description": "", "apply_type": "unknown"})
    jid = autopilot._job_id("https://c.example/1")
    with core.db() as c:
        c.execute("UPDATE jobs SET status='scored', score=90 WHERE id=?", (jid,))
    monkeypatch.setattr(autopilot, "known_contact", lambda j: {"email": "hr@co1.example", "confidence": "high", "source": "jd"})
    monkeypatch.setattr(autopilot, "in_send_window", lambda c: True)
    monkeypatch.setattr(autopilot, "domain_recently_emailed", lambda d, n: False)
    monkeypatch.setattr(autopilot, "fresh_valid_contact", lambda e: True)
    monkeypatch.setattr(autopilot.composer, "compose", lambda *a, **k: {"subject": "Hello", "body": "b"})
    monkeypatch.setattr(autopilot.composer, "polish", lambda b, model=None: b)
    monkeypatch.setattr(autopilot.time, "sleep", lambda s: None)
    monkeypatch.setattr(core, "real_actions_allowed", lambda profile: (True, ""))
    monkeypatch.setattr(core, "sent_today", lambda: 0)
    monkeypatch.setattr(autopilot, "process_inbox", lambda p: {})
    import selected_apply
    monkeypatch.setattr(selected_apply, "_submission_guard", lambda *a, **k: None)
    return p, jid


def test_email_phase_records_sent_email_only_on_success(mail_env, monkeypatch):
    p, jid = mail_env
    c = autopilot.cfg(p)
    monkeypatch.setattr(core, "dispatch_outreach", lambda *a, **k: None)
    out = autopilot.email_phase(p, c, False)
    assert out["emailed"] == 1
    assert out["sent_emails"] == [{"job_id": jid, "company": "Co1", "title": "DevOps",
                                   "to_email": "hr@co1.example", "subject": "Hello"}]


def test_email_phase_dry_and_error_record_nothing(mail_env, monkeypatch):
    p, jid = mail_env
    c = autopilot.cfg(p)
    out = autopilot.email_phase(p, c, True)
    assert out["sent_emails"] == [] and len(out["dry_drafts"]) == 1

    def boom(*a, **k):
        raise OSError("smtp down")
    monkeypatch.setattr(core, "dispatch_outreach", boom)
    with core.db() as db:
        db.execute("UPDATE jobs SET status='scored' WHERE id=?", (jid,))
    out = autopilot.email_phase(p, c, False)
    assert out["emailed"] == 0 and out["sent_emails"] == []


# ---------------------------------------------------------------- save_run_summary
def _save(summary, monkeypatch, kind=None):
    rid = "run-" + uuid.uuid4().hex[:6]
    monkeypatch.setenv("JOBHUB_RUN_ID", rid)
    core.save_run_summary(summary, kind=kind)
    with core.db() as c:
        row = c.execute("SELECT value FROM kv WHERE key=?", ("run_summary:" + rid,)).fetchone()
    return json.loads(row[0])


def test_save_run_summary_persists_details_and_redacts(monkeypatch):
    s = autopilot.outcome_summary(_zero_summary())
    s["details"]["phase_notes"].append("login failed password=hunter2 here")
    saved = _save(s, monkeypatch)
    assert saved["details"]["held_count"] == 30
    assert "hunter2" not in json.dumps(saved)
    assert "held_jobs" not in saved  # top-level keys stay as before
    assert saved["emails_sent"] == 0


def test_save_run_summary_caps_and_budget(monkeypatch):
    d = autopilot.outcome_summary(_zero_summary(0))["details"]
    d["discovered_jobs"] = [{"job_id": i, "title": "t" * 5000, "company": "c", "location": "", "source": "s",
                             "score": 1.5, "status": "scored", "reason": ""} for i in range(200)]
    d["held_jobs"] = [{"job_id": i, "title": "t", "company": "c", "platform": "p", "reason": "r" * 900} for i in range(100)]
    d["phase_notes"] = ["n"] * 40
    d["email_lookup"]["reasons"] = {f"r{i}": i for i in range(30)}
    saved = _save({"emails_sent": 2, "details": d}, monkeypatch)
    sd = saved["details"]
    assert saved["emails_sent"] == 2
    assert len(sd["discovered_jobs"]) <= 50 and len(sd["held_jobs"]) <= 30
    assert len(sd["phase_notes"]) == 10 and len(sd["email_lookup"]["reasons"]) == 8
    assert all(len(j["title"]) <= 220 for j in sd["discovered_jobs"])
    assert len(json.dumps(sd).encode()) <= 32768


def test_save_run_summary_ignores_malformed_details(monkeypatch):
    for bad in ("x", 5, [1], None):
        saved = _save({"emails_sent": 3, "details": bad}, monkeypatch)
        assert saved == {"emails_sent": 3}
    d = {"held_jobs": [{"job_id": True, "title": 5, "reason": ["x"]}], "held_count": True}
    sd = _save({"emails_sent": 1, "details": d}, monkeypatch)["details"]
    assert sd["held_jobs"][0]["job_id"] is None and sd["held_jobs"][0]["title"] == ""
    assert sd["held_count"] == 0


# ---------------------------------------------------------------- run_status derives details from the log
def _make_run(tmp_path, log_text, kind="autopilot", summary=None):
    rid = "ap-" + uuid.uuid4().hex[:6]
    log = tmp_path / f"{rid}.log"
    if isinstance(log_text, bytes):
        log.write_bytes(log_text)
    elif log_text is not None:
        log.write_text(log_text, encoding="utf-8")
    Path(str(log) + ".exit").write_text("0\n")
    with core.db() as c:
        cols = [r[1] for r in c.execute("PRAGMA table_info(runs)")]
        vals = {"id": rid, "kind": kind, "log": str(log), "pid": 0, "started": core.now_iso(), "dry_run": 0, "args": "{}"}
        vals = {k: v for k, v in vals.items() if k in cols}
        c.execute(f"INSERT INTO runs({','.join(vals)}) VALUES({','.join('?' * len(vals))})", list(vals.values()))
        if summary is not None:
            c.execute("INSERT INTO kv(key,value) VALUES(?,?)", ("run_summary:" + rid, json.dumps(summary)))
    return rid


def _log(summary):
    return "starting\nphase: email\nSUMMARY " + json.dumps(summary, indent=2) + "\n"


def test_run_status_derives_details_from_log_for_zero_run(tmp_path):
    rid = _make_run(tmp_path, _log(_zero_summary()), summary={"emails_sent": 0})
    with core.db() as c:
        before = c.execute("SELECT value FROM kv WHERE key=?", ("run_summary:" + rid,)).fetchone()[0]
    st = core.run_status(rid)
    d = st["outcome_summary"]["details"]
    assert d["held_count"] == 30 and d["email_lookup"]["lookups"] == 24
    assert d["email_lookup"]["deferred"] == 156
    assert any("Email: 24 lookups" in n for n in d["phase_notes"])
    with core.db() as c:  # read-only: nothing persisted
        assert c.execute("SELECT value FROM kv WHERE key=?", ("run_summary:" + rid,)).fetchone()[0] == before


def test_run_status_does_not_guess_recipients_for_historical_send(tmp_path):
    s = _zero_summary(0)
    s["email"].update({"emailed": 1})
    s["email"].pop("sent_emails")
    rid = _make_run(tmp_path, _log(s), summary={"emails_sent": 1})
    st = core.run_status(rid)
    assert st["outcome_summary"]["emails_sent"] == 1
    assert st["outcome_summary"]["details"]["sent_emails"] == []


def test_run_status_keeps_stored_details(tmp_path):
    rid = _make_run(tmp_path, _log(_zero_summary()), summary={"emails_sent": 0, "details": {"held_count": 2}})
    assert core.run_status(rid)["outcome_summary"]["details"] == {"held_count": 2}


@pytest.mark.parametrize("content", [
    None,
    "",
    "no summary here\n",
    "SUMMARY {not json\n",
    "SUMMARY [1, 2]\n",
    b"\xff\xfe\x00SUMMARY {\xff",
    "x" * 600000,
    "SUMMARY {\n" + "y" * 600000,
], ids=["missing", "empty", "no-summary", "bad-json", "non-object", "binary", "huge", "huge-summary"])
def test_run_status_survives_bad_logs(tmp_path, content):
    rid = _make_run(tmp_path, content, summary={"emails_sent": 0})
    st = core.run_status(rid)
    assert st["outcome_summary"] == {"emails_sent": 0}


def test_details_from_log_handles_summary_at_file_start(tmp_path):
    p = tmp_path / "a.log"
    p.write_text("SUMMARY " + json.dumps(_zero_summary(1)), encoding="utf-8")
    assert core._details_from_autopilot_log(str(p))["held_count"] == 1
    assert core._details_from_autopilot_log(str(tmp_path / "missing.log")) is None


# ---------------------------------------------------------------- review fixes
def test_career_apply_results_shape_is_listed():
    s = _zero_summary(0)
    s["career_apply"] = {"dry_run": False, "applied": 0, "failed": 1, "results": [
        {"job": "Platform Role @ Acme", "status": "unconfirmed", "state": "needs_review", "reason": "check",
         "filled": 3, "reason_code": None, "network_error": None}]}
    item = autopilot.outcome_summary(s)["details"]["applications_items"][0]
    assert (item["title"], item["company"], item["platform"]) == ("Platform Role", "Acme", "career")
    assert item["state"] == "needs_review" and item["status"] == "unconfirmed" and item["reason"] == "check"
    s["career_apply"] = {"outcomes": [{"title": "T", "company": "C", "job_id": 4, "state": "closed"}]}
    item = autopilot.outcome_summary(s)["details"]["applications_items"][0]
    assert (item["title"], item["company"], item["job_id"]) == ("T", "C", 4)


def test_sent_emails_over_budget_degrades_instead_of_dropping_details():
    d = autopilot.outcome_summary(_zero_summary(0))["details"]
    d["sent_emails"] = [{"job_id": i, "company": "\u00e9" * 200, "title": "\u4e2d" * 200,
                         "to_email": "\u00fc" * 200, "subject": "\u00df" * 200} for i in range(50)]
    out = core._sanitize_run_details(d)
    assert out is not None
    assert len(json.dumps(out).encode("utf-8")) <= 32768
    assert out["phase_notes"] == d["phase_notes"] and out["held_count"] == 0
    assert len(out["sent_emails"]) < 50


def test_max_job_id_error_returns_none_and_skips_discovered_jobs(monkeypatch):
    class Boom:
        def __enter__(self):
            raise RuntimeError("db down")

        def __exit__(self, *a):
            return False
    monkeypatch.setattr(core, "db", lambda: Boom())
    assert autopilot._max_job_id() is None
    summary = {}
    max_job_id = autopilot._max_job_id()
    if max_job_id is not None:  # same guard as run(): never query `id > 0`
        summary["discovered_jobs"] = autopilot._discovered_jobs(max_job_id)
    assert "discovered_jobs" not in summary


def test_discovery_note_is_honest_when_counts_differ():
    s = _zero_summary(0)
    s["discovered_jobs_total"] = 120
    s["scoring"] = {"scored": 7, "skipped": 3}
    notes = autopilot.outcome_summary(s)["details"]["phase_notes"]
    assert "Discovery: 120 new jobs added." in notes
    assert "Scoring: 7 scored, 3 skipped." in notes


def test_email_error_keeps_nonzero_counts():
    s = _zero_summary(0)
    s["email"] = {"error": "smtp down", "emailed": 2, "lookups": 5, "reasons": {"a": True, "b": 3, "c": "x"}}
    d = autopilot.outcome_summary(s)["details"]
    assert "Email: smtp down (2 sent, 5 lookups)." in d["phase_notes"]
    assert d["email_lookup"]["reasons"] == {"b": 3}


def test_non_dict_phases_do_not_crash():
    s = _zero_summary(0)
    s["platform_apply"] = ["junk", None, {"platform": "naukri", "application_outcomes": []}]
    s["career_apply"] = "junk"
    s["email"] = "junk"
    d = autopilot.outcome_summary(s)["details"]
    assert any(n.startswith("Naukri") for n in d["phase_notes"])


def test_sanitizer_rejects_nan_negative_and_non_str_notes():
    raw = {"discovered_jobs": [{"job_id": 1, "score": float("nan")}, {"job_id": 2, "score": float("inf")},
                               {"job_id": 3, "score": 5}],
           "discovered_counts": {"a": -1, "b": 2}, "scoring": {"scored": -4, "skipped": 2},
           "email_lookup": {"lookups": -1, "deferred": 3, "reasons": {"x": -5, "y": 1}}, "held_count": -2,
           "phase_notes": [1, None] + ["n"] * 12}
    out = core._sanitize_run_details(raw)
    assert [j["score"] for j in out["discovered_jobs"]] == [None, None, 5]
    assert out["discovered_counts"] == {"b": 2}
    assert out["scoring"] == {"scored": 0, "skipped": 2}
    assert out["email_lookup"]["lookups"] == 0 and out["email_lookup"]["deferred"] == 3
    assert out["email_lookup"]["reasons"] == {"y": 1}
    assert out["held_count"] == 0
    assert out["phase_notes"] == ["n"] * 10


def test_log_with_overflowing_number_is_ignored(tmp_path):
    p = tmp_path / "o.log"
    p.write_text('SUMMARY {"email": {"emailed": 1e999}, "dry_run": false}', encoding="utf-8")
    assert core._details_from_autopilot_log(str(p)) is None


def test_runs_listing_skips_log_details(monkeypatch, tmp_path):
    os.environ.setdefault("JOBHUB_API_TOKEN", "t" * 40)
    from fastapi.testclient import TestClient
    import api
    calls = []
    monkeypatch.setattr(core, "dispatch_queue", lambda: None)
    monkeypatch.setattr(core, "run_status", lambda rid, tail=40, **kw: calls.append((rid, kw)) or {"run_id": rid})
    rid = _make_run(tmp_path, "x", summary={"emails_sent": 0})
    client = TestClient(api.create_app())
    h = {"Authorization": "Bearer " + os.environ["JOBHUB_API_TOKEN"]}
    client.get("/api/v1/runs", headers=h)
    assert calls and all(kw == {"include_details": False} for _, kw in calls)
    calls.clear()
    client.get(f"/api/v1/runs/{rid}", headers=h)
    assert calls and all("include_details" not in kw for _, kw in calls)
