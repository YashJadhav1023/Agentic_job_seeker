"""Regressions for R-11: TZ propagation in _launch and instant-based daily cap counts."""
from datetime import datetime, timedelta, timezone
import time
from types import SimpleNamespace

import pytest

import core
import selected_apply

IST = timezone(timedelta(hours=5, minutes=30))


@pytest.fixture
def ist_today(monkeypatch):
    """Pin 'today' to 2026-12-16 in Asia/Kolkata."""
    if hasattr(time, "tzset"):
        old_tz = core.os.environ.get("TZ")
        monkeypatch.setenv("TZ", "Asia/Kolkata")
        time.tzset()

        class FixedDateTime(datetime):
            @classmethod
            def now(cls, tz=None):
                base = datetime(2026, 12, 16, 4, 30, 0, tzinfo=timezone.utc)
                return base.astimezone(tz) if tz else base.replace(tzinfo=None)

        monkeypatch.setattr(core, "datetime", FixedDateTime)
        try:
            yield
        finally:
            if old_tz is None:
                monkeypatch.delenv("TZ", raising=False)
            else:
                monkeypatch.setenv("TZ", old_tz)
            time.tzset()
    else:
        monkeypatch.setattr(core, "start_of_today_iso", lambda: "2026-12-16T00:00:00+05:30")
        yield


def test_launch_passes_tz_to_child(tmp_path, monkeypatch):
    captured = {}

    def fake_popen(argv, **kwargs):
        captured["argv"] = argv
        captured["env"] = kwargs.get("env") or {}
        return SimpleNamespace(pid=12345, poll=lambda: None)

    monkeypatch.setenv("TZ", "Asia/Kolkata")
    monkeypatch.setattr(core, "clear_stale_browser_locks", lambda: [])
    monkeypatch.setattr(core, "_windows_process", lambda pid: (None, None))
    monkeypatch.setattr(core.subprocess, "Popen", fake_popen)

    core._launch("run-r9-tz", "autopilot", ["-c", "pass"], tmp_path, {}, True, {})
    assert captured["env"].get("TZ") == "Asia/Kolkata"


def test_daily_counters_count_mixed_offsets_by_instant(tmp_path, monkeypatch, ist_today):
    monkeypatch.setattr(core, "TOOLS", tmp_path)
    with core.db() as db:
        db.executemany(
            "INSERT INTO emails_sent(to_email,domain,subject,sent_at,result) VALUES(?,?,?,?,?)",
            [
                ("a@example.test", "a.test", "s1", "2026-12-16T00:30:00+05:30", "sent"),
                ("b@example.test", "b.test", "s2", "2026-12-15T19:30:00+00:00", "sent"),
                ("c@example.test", "c.test", "s3", "2026-12-15T18:00:00+00:00", "sent"),
            ],
        )
        db.executemany(
            "INSERT INTO applications(platform,title,company,location,url,status,at) VALUES(?,?,?,?,?,?,?)",
            [
                ("linkedin", "Eng 1", "Co", "IN", "https://example.test/1", "applied", "2026-12-16T00:30:00+05:30"),
                ("career", "Eng 2", "Co", "IN", "https://example.test/2", "applied", "2026-12-15T19:30:00+00:00"),
                ("linkedin", "Eng 3", "Co", "IN", "https://example.test/3", "applied", "2026-12-15T18:00:00+00:00"),
            ],
        )

    assert core.sent_today() == 2
    assert core.applied_today() == 2


def test_selected_apply_daily_cap_refuses_with_mixed_offsets(ist_today):
    with core.db() as db:
        db.executemany(
            "INSERT INTO applications(platform,title,company,location,url,status,at) VALUES(?,?,?,?,?,?,?)",
            [
                ("career", "Eng 1", "Co", "IN", "https://example.test/c1", "applied", "2026-12-16T00:30:00+05:30"),
                ("career", "Eng 2", "Co", "IN", "https://example.test/c2", "applied", "2026-12-15T19:30:00+00:00"),
            ],
        )
        total_cap_profile = {
            "limits": {"max_applies_per_day_total": 2},
            "autopilot": {"career_apply_max_per_day": 5},
        }
        career_cap_profile = {
            "limits": {"max_applies_per_day_total": 10},
            "autopilot": {"career_apply_max_per_day": 2},
        }
        assert selected_apply.career_cap_available(total_cap_profile, db, False) is False
        assert selected_apply.career_cap_available(career_cap_profile, db, False) is False
