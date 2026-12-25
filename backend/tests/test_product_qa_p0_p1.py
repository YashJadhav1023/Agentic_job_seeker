"""Regression tests for P0/P1 product QA fixes:
1. email_scanner.send_approved_reply refuses automated/non-recruiting senders at send time (even for legacy pending rows).
2. autopilot.score_job rejects remote jobs restricted strictly to another country while allowing home/global/anywhere remote.
"""
import pytest


def test_send_approved_reply_blocks_automated_and_junk_senders(tmp_path, monkeypatch):
    import core
    import email_scanner

    monkeypatch.setattr(core, "DB_PATH", tmp_path / "hub.db")
    monkeypatch.setattr(core, "ROOT", tmp_path)
    (tmp_path / "data").mkdir()
    email_scanner._init_db()
    sent = []
    monkeypatch.setattr(core, "send_via_gmail", lambda *a, **k: sent.append(a))
    monkeypatch.setattr(core, "read_secret", lambda name: "app-pw" if name == "gmail_app_password" else "")
    profile = {
        "hr_outreach": {"gmail_user": "me@acme.com"},
        "safety": {"confirmed_by_user": True, "dry_run_default": False},
    }

    bad_senders = [
        ("m1", "donotreply_mailer@naukri.com"),
        ("m2", "newsletters-noreply@linkedin.com"),
        ("m3", "noreply@connect.in"),
        ("m4", "opt.out@logicmonitor.com"),
        ("m5", "candidate-privacy@tracelink.com"),
    ]
    ids = []
    with core.db() as db:
        for mid, sender in bad_senders:
            cur = db.execute(
                "INSERT INTO email_replies(message_id, from_email, subject, body, classification, draft_reply, status, created_at) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (mid, sender, "Subject", "Body", "interview_invite", "Draft reply", "pending_review", core.now_iso()),
            )
            ids.append((cur.lastrowid, sender))

    for rid, sender in ids:
        res = email_scanner.send_approved_reply(rid, profile=profile)
        assert res["ok"] is False, f"expected refusal for {sender}: {res}"
        assert "automated" in res["error"].lower() or "non-recruiting" in res["error"].lower()
    assert sent == []


def test_send_approved_reply_allows_human_recruiter_on_board_domain(tmp_path, monkeypatch):
    import core
    import email_scanner

    monkeypatch.setattr(core, "DB_PATH", tmp_path / "hub.db")
    monkeypatch.setattr(core, "ROOT", tmp_path)
    (tmp_path / "data").mkdir()
    email_scanner._init_db()
    sent = []
    monkeypatch.setattr(core, "send_via_gmail", lambda *a, **k: sent.append(a))
    monkeypatch.setattr(core, "real_actions_allowed", lambda _p: (True, ""))
    monkeypatch.setattr(core, "read_secret", lambda name: "app-pw" if name == "gmail_app_password" else "")
    profile = {
        "hr_outreach": {"gmail_user": "me@acme.com"},
        "safety": {"confirmed_by_user": True, "dry_run_default": False},
    }
    with core.db() as db:
        cur = db.execute(
            "INSERT INTO email_replies(message_id, from_email, subject, body, classification, draft_reply, status, created_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            ("m-human", "sarah.recruiter@linkedin.com", "Interview", "Let's chat", "interview_invite", "Thanks Sarah!", "pending_review", core.now_iso()),
        )
        rid = cur.lastrowid
    res = email_scanner.send_approved_reply(rid, profile=profile)
    assert res["ok"] is True
    assert len(sent) == 1


@pytest.mark.parametrize(
    "location,expected_reason",
    [
        ("Argentina - Remote", "Only for people in Argentina"),  # B46: Remote is not another country's remote
        ("Mexico - Remote", "Only for people in Mexico"),
        ("Brazil - Remote", "Only for people in Brazil"),
        ("US Only - Remote", "Not open to people in India"),
        ("Remote - US", "Not open to people in India"),
        ("Remote - U.S.", "Not open to people in India"),
        ("Remote (UK)", "Not open to people in India"),
        ("Remote (U.K.)", "Not open to people in India"),
        ("US, Remote", "Not open to people in India"),
        ("EMEA - Remote", "Not open to people in India"),
        ("AMER - Remote", "Not open to people in India"),
        ("EU - Remote", "Not open to people in India"),
        ("APAC Only - Remote", ""),
        ("India / US - Remote", ""),
        ("India - Remote", ""),
        ("Remote", ""),
        ("Pune, Maharashtra, India (Remote)", ""),
        ("Global - Remote", ""),
        ("Anywhere - Remote", ""),
        ("India - Hybrid; Pune, Maharashtra, India", ""),
        ("London, UK (Hybrid)", "location outside search preferences"),
        ("San Jose, Costa Rica", "location outside search preferences"),
    ],
)
def test_score_job_filters_foreign_country_remote(location, expected_reason):
    import autopilot

    profile = {
        "applicant": {"location": {"country": "India", "city": "Pune"}, "experience_years": 2},
        "search": {
            "keywords": ["DevOps Engineer"],
            "locations": ["Pune", "Bangalore", "Remote"],
            "title_include": "devops|cloud|sre",
            "title_exclude": "senior",
        },
        "limits": {},
    }
    cfg = {"company_blocklist": [], "max_years_tolerance": 1}
    rp = {"skills": {"Kubernetes", "Docker", "Terraform", "AWS"}}
    job = {
        "title": "DevOps Engineer",
        "company": "Acme",
        "location": location,
        "description": "Looking for a DevOps Engineer with Kubernetes, Docker, Terraform, and AWS experience. " * 4,
    }
    score, _matched, reason = autopilot.score_job(profile, cfg, rp, job)
    if expected_reason:
        assert score == 0 and reason == expected_reason
    else:
        assert reason == "" and score >= 70


@pytest.mark.parametrize(
    "location,expected_reason",
    [
        ("Argentina - Remote", "Only for people in Argentina"),
        ("Mexico - Remote", "Only for people in Mexico"),
        ("US Only - Remote", "Not open to people in India"),
        ("EMEA - Remote", "Not open to people in India"),
    ],
)
def test_score_job_filters_foreign_remote_without_remote_opt_in(location, expected_reason):
    import autopilot

    profile = {
        "applicant": {"location": {"country": "India", "city": "Pune"}, "experience_years": 2},
        "search": {
            "keywords": ["DevOps Engineer"],
            "locations": ["Pune", "Bangalore"],
            "title_include": "devops|cloud|sre",
            "title_exclude": "senior",
        },
        "limits": {},
    }
    cfg = {"company_blocklist": [], "max_years_tolerance": 1}
    rp = {"skills": {"Kubernetes", "Docker", "Terraform", "AWS"}}
    job = {
        "title": "DevOps Engineer",
        "company": "Acme",
        "location": location,
        "description": "Looking for a DevOps Engineer with Kubernetes, Docker, Terraform, and AWS experience. " * 4,
    }
    score, _matched, reason = autopilot.score_job(profile, cfg, rp, job)
    assert score == 0 and reason == expected_reason


def test_foreign_remote_handles_string_applicant_location():
    import autopilot

    assert autopilot._foreign_remote_mismatch({"applicant": {"location": "Pune, India"}}, "US - Remote") == ""
    assert autopilot._foreign_remote_mismatch({"applicant": "not-a-dict"}, "US - Remote") == ""
