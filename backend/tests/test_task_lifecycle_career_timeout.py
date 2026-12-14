"""A stuck company career form must not eat the whole 25-minute form phase (live 2026-12-14: one form ran
07:10-07:35 with no output). Each job gets the same per-job limit as selected apply; the run moves on."""
import sys
import time
import types

import pytest

import career_apply as ca

PROFILE = {"limits": {"apply_job_timeout_sec": 1}, "applicant": {}}
JOBS = [{"id": "stuck", "url": "https://jobs.a.example/1", "title": "SRE", "company": "A"},
        {"id": "next", "url": "https://jobs.b.example/2", "title": "SRE", "company": "B"}]


@pytest.mark.parametrize("dry,stuck_status", [(False, "unconfirmed"), (True, "error")])
def test_stuck_career_form_times_out_and_next_job_runs(monkeypatch, tmp_path, dry, stuck_status):
    class PW:
        def __enter__(self):
            return object()

        def __exit__(self, *a):
            return False

    class Ctx:
        pages = [object()]

        def set_default_timeout(self, ms):
            pass

        def set_default_navigation_timeout(self, ms):
            pass

        def close(self):
            pass

    class Browser:
        def new_context(self, **k):
            return Ctx()

        def close(self):
            pass

    ran = []

    def apply_one(ctx, job, F, dry, ask=None, human=None, account=None, ask_user=None, **k):
        ran.append(job["id"])
        if job["id"] == "stuck":
            end = time.monotonic() + 30
            while time.monotonic() < end:  # a page that never answers
                time.sleep(0.05)
        return {"job_id": job["id"], "status": "applied", "submission_confirmed": True}

    monkeypatch.setitem(sys.modules, "playwright.sync_api", types.SimpleNamespace(sync_playwright=lambda: PW()))
    monkeypatch.setattr(ca, "ROOT", tmp_path)
    monkeypatch.setattr(ca, "apply_one", apply_one)
    monkeypatch.setattr(ca, "facts", lambda profile, rt: {})
    monkeypatch.setattr(ca, "tailored_cover", lambda F, j: "")
    monkeypatch.setattr(ca, "make_human", lambda profile, x: None)
    monkeypatch.setattr(ca, "make_asker", lambda F, j: None)
    monkeypatch.setattr(ca, "make_account", lambda profile, F, j: None)
    monkeypatch.setattr(ca, "make_user_asker", lambda profile, j: None)

    t0 = time.monotonic()
    out = ca.run_batch(PROFILE, JOBS, dry, emit=lambda s: None, pause=(0, 0),
                       launch_fn=lambda p, headless=True: Browser(), on_result=lambda j, r: None)
    assert time.monotonic() - t0 < 10
    assert ran == ["stuck", "next"]
    first, second = out
    assert first["job_id"] == "stuck" and first["status"] == stuck_status
    assert first.get("reason_code") == "job_timeout"
    assert second["job_id"] == "next" and second["status"] == "applied"
