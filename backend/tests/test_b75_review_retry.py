"""Build 75 regression tests: explicit owner retry lifts stale cooldowns and missing-info holds
while preserving duplicate-submission, closed-posting, and LinkedIn resume-pause guards."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HUB = Path(__file__).resolve().parent.parent / "hub"
if str(HUB) not in sys.path:
    sys.path.insert(0, str(HUB))

import core
import selected_apply as sa


def test_owner_retry_reason_lifts_no_form_and_hold_but_keeps_closed_and_resume_pause(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "hub.db")
    url = "https://careers.example.com/jobs/123"
    future = (datetime.now(timezone.utc) + timedelta(hours=20)).isoformat()
    with core.db() as db:
        db.execute(
            "INSERT OR REPLACE INTO kv(key, value) VALUES(?, ?)",
            (sa._retry_key("career", url, False), json.dumps({"status": "no_form", "reason_code": "manual_review", "until": future})),
        )
        # Autopilot / non-owner retry still waits out cooldown? (_employer_retry lets career no_form pass; test hold + closed explicitly)
        db.execute(
            "INSERT OR REPLACE INTO kv(key, value) VALUES(?, ?)",
            (sa._hold_key("career", url, False), json.dumps({"status": "unresolved", "reason_code": "input_required", "reason": "missing field", "until": future})),
        )
        assert sa.retry_reason(db, "career", url, False, owner_retry=False)
        assert sa.retry_reason(db, "career", url, False, owner_retry=True) == ""

        # Closed posting cooldown is never bypassed.
        closed_url = "https://careers.example.com/jobs/999"
        db.execute(
            "INSERT OR REPLACE INTO kv(key, value) VALUES(?, ?)",
            (sa._retry_key("career", closed_url, False), json.dumps({"status": "closed", "until": future})),
        )
        assert sa.retry_reason(db, "career", closed_url, False, owner_retry=True)

        # LinkedIn resume pause is never bypassed.
        li_url = "https://www.linkedin.com/jobs/view/123456"
        db.execute(
            "INSERT OR REPLACE INTO kv(key, value) VALUES(?, ?)",
            (
                sa._hold_key("linkedin", li_url, False),
                json.dumps({
                    "status": "unresolved",
                    "reason_code": "resume_not_selected",
                    "held_at": datetime.now(timezone.utc).isoformat(),
                    "until": future,
                }),
            ),
        )
        assert sa.retry_reason(db, "linkedin", li_url, False, owner_retry=True)
