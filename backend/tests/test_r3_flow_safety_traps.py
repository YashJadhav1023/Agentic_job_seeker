"""Regression traps for Round 3 apply-flow safety review (#100):
only_saved fail-closed checks, only_submit exclusions, AF-3 target validation,
AF-6 probe.close(), AF-12 continue dedup, AF-13 state-before-city timezone, AF-14 _uploaded_doc."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

import career_apply_blanks as blanks
import career_apply_browser as cb
import copilot
import core
import selected_apply as sa


class _FakeReq:
    def __init__(self, url: str, body: str | None, method: str = "POST"):
        self.url, self.post_data, self.method = url, body, method
        self.redirected_to = None


def _traffic(req: _FakeReq, status: int) -> blanks.Traffic:
    t = blanks.Traffic.__new__(blanks.Traffic)
    t.on, t.writes, t.sockets, t.pages, t.checks = True, [req], 0, 1, []
    t.ctx = SimpleNamespace(pages=[object()])
    t.sites = {"quillmoor.com"}
    t.status = {req: status}
    t._later = lambda: False
    return t


@pytest.mark.parametrize("url,body,status", [
    ("https://careers.quillmoor.com/api/save", None, 0),
    ("https://careers.quillmoor.com/api/save-and-apply", '{"apply":true}', 500),
    ("https://careers.quillmoor.com/api/save_submit_v2", '{"final":true}', 500),
    ("https://careers.quillmoor.com/api/save-draft", None, 500),
    ("https://careers.quillmoor.com/api/save-application", '{"complete":true}', 200),
    ("https://careers.quillmoor.com/api/draft/save-final", '{"draft":true}', 500),
    ("https://careers.quillmoor.com/api/draft/save", '{"action":"submit"}', 500),
])
def test_only_saved_rejects_unsafe_or_unreadable_writes(url, body, status):
    t = _traffic(_FakeReq(url, body), status)
    assert t.only_saved() is False


@pytest.mark.parametrize("url,body,status", [
    ("https://careers.quillmoor.com/apply/4711/draft/save", "name=Nila+Verran", 200),
    ("https://careers.quillmoor.com/apply/4711/draft/save", "name=Nila+Verran", 500),
    ("https://careers.quillmoor.com/apply/4711/draft/save", "name=Nila+Verran", 0),
])
def test_only_saved_allows_explicit_readable_draft_save(url, body, status):
    t = _traffic(_FakeReq(url, body), status)
    assert t.only_saved() is True


@pytest.mark.parametrize("label", ["Add education", "Verify email", "Proceed to final screen"])
def test_only_submit_excludes_non_submit_actions(label):
    btn = {"text": label, "aria": "", "tag": "button", "type": "submit", "only_submit": True}
    assert cb._site_nav_kind(btn) is None


def test_only_submit_keeps_step_button_as_next():
    btn = {"text": "Go to step 2", "aria": "", "tag": "button", "type": "submit", "only_submit": True}
    assert cb._site_nav_kind(btn) == "next"


def test_only_submit_still_recognizes_unknown_wording_submit():
    btn = {"text": "Zustimmen", "aria": "", "tag": "button", "type": "submit", "only_submit": True}
    assert cb._site_nav_kind(btn) == "submit"


def test_owner_timezone_prefers_state_over_ambiguous_city():
    prof = {"applicant": {"location": {"city": "Portland", "state": "ME", "country": "United States"}}}
    assert str(core.owner_timezone(prof)) == "America/New_York"
    prof_or = {"applicant": {"location": {"city": "Portland", "state": "Oregon", "country": "United States"}}}
    assert str(core.owner_timezone(prof_or)) == "America/Los_Angeles"


def test_context_alive_ignores_probe_close_error():
    class _Probe:
        def close(self):
            raise RuntimeError("close hiccup")

    class _AliveCtx:
        def new_page(self):
            return _Probe()

    ex = sa.BrowserExecutor.__new__(sa.BrowserExecutor)
    ex.context = _AliveCtx()
    assert ex._context_alive() is True


def test_mark_submitted_validates_running_target_before_deciding(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "jobs.db")
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(core, "SECRETS", tmp_path / "secrets")
    core.migrate() if hasattr(core, "migrate") else None
    with core.db() as db:
        jid = db.execute(
            "INSERT INTO jobs(source,url,title,company,status,score,matched,apply_url) VALUES('career','','Role','Co','queued',80,'[]','')"
        ).lastrowid
        db.execute(
            "INSERT INTO application_tasks(batch_id,job_id,method,target_url,dry_run,state,previous_status,stage,created_at,updated_at) "
            "VALUES('b1',?,'career','',0,'running','scored','{\"stage\":\"filling\",\"attempted\":false}',?,?)",
            (jid, core.now_iso(), core.now_iso()),
        )
    with pytest.raises(ValueError, match="valid posting URL"):
        copilot.mark_submitted(jid)
    with core.db() as db:
        assert db.execute("SELECT value FROM kv WHERE key=?", (f"owner_decision:{jid}",)).fetchone() is None


def test_enqueue_dedups_waiting_continue_rows(tmp_path, monkeypatch):
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4\n%%EOF")
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "jobs.db")
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(core, "SECRETS", tmp_path / "secrets")
    prof = {
        "applicant": {"name": "Nila Verran", "email": "nila@example.com", "resume_path": str(resume)},
        "compensation": {"current_ctc_inr": 0, "notice_period_days": 0},
        "safety": {"dry_run_default": False, "confirmed_by_user": True},
        "limits": {"max_applies_per_day_total": 1, "max_applies_per_run_per_platform": 1},
        "autopilot": {"career_apply_max_per_run": 1, "career_apply_max_per_day": 10},
    }
    monkeypatch.setattr(core, "load_profile", lambda: prof)
    monkeypatch.setattr(core, "live_apply_allowed", lambda p: (True, ""))
    monkeypatch.setattr(core, "applied_today", lambda: 1)
    monkeypatch.setattr(sa, "_used_today", lambda db: 1)
    with core.db() as db:
        jid = db.execute(
            "INSERT INTO jobs(source,url,title,company,status,score,matched) VALUES('career','https://careers.quillmoor.com/jobs/1','Role','Quillmoor','scored',80,'[]')"
        ).lastrowid
    sa.enqueue(prof, [jid], False, by_owner=True)
    sa.enqueue(prof, [jid], False, by_owner=True)
    with core.db() as db:
        rows = db.execute("SELECT state,result FROM application_tasks WHERE job_id=?", (jid,)).fetchall()
    assert len(rows) == 1 and rows[0]["state"] == "cancelled" and json.loads(rows[0]["result"])["continue"] is True
