"""Tests for N15: Review bulk retry forwards multi-lane run metadata."""
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hub"))
TOKEN = "t" * 40
os.environ.setdefault("JOBHUB_API_TOKEN", TOKEN)

from fastapi.testclient import TestClient  # noqa: E402

import api  # noqa: E402
import core  # noqa: E402
import review_inbox  # noqa: E402

H = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def isolated_env(tmp_path, monkeypatch):
    src = (Path(__file__).resolve().parent.parent / "profile.example.yaml").read_text()
    resume_file = tmp_path / "resume.pdf"
    resume_file.write_bytes(b"%PDF-1.4\n%test\n")
    src = src.replace("/app/data/resume.pdf", str(resume_file))
    prof = tmp_path / "profile.yaml"
    prof.write_text(src, encoding="utf-8")

    db_path = tmp_path / "jobs.db"
    monkeypatch.setenv("JOBHUB_PROFILE", str(prof))
    monkeypatch.setenv("JOBHUB_DB", str(db_path))
    monkeypatch.setenv("JOBHUB_API_TOKEN", TOKEN)
    monkeypatch.setattr(core, "PROFILE_PATH", prof)
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(core, "DB_PATH", db_path)
    monkeypatch.setattr(api, "lockout", api._Lockout(max_fail=3, window=60, ban=60))
    return tmp_path


def _add_job(idx: int, *, url: str, apply_url: str | None = None) -> int:
    now = f"2026-12-16T10:{idx:02d}:00+05:30"
    with core.db() as db:
        cur = db.execute(
            "INSERT INTO jobs(source, ext_id, url, apply_url, title, company, location, status, found_at, updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            ("linkedin", str(2000 + idx), url, apply_url, f"Role {idx}", f"Company {idx}", "Bengaluru", "scored", now, now),
        )
        return cur.lastrowid


def _add_review_task(job_id: int, *, method: str, target_url: str) -> None:
    now = "2026-12-15T10:30:00+05:30"
    with core.db() as db:
        db.execute(
            "INSERT INTO application_tasks(batch_id, job_id, run_id, method, target_url, dry_run, state, "
            "previous_status, created_at, updated_at, result) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (f"batch-{job_id}", job_id, "old-run", method, target_url, 1, "failed", "scored", now, now,
             json.dumps({"status": "error", "reason_code": "navigation_failed", "reason": "Timed out"})),
        )


def test_review_retry_forwards_multi_lane_metadata(isolated_env, monkeypatch):
    j1 = _add_job(1, url="https://boards.greenhouse.io/acme/jobs/1", apply_url="https://boards.greenhouse.io/acme/jobs/1")
    j2 = _add_job(2, url="https://jobs.lever.co/beta/2", apply_url="https://jobs.lever.co/beta/2")
    j3 = _add_job(3, url="https://www.linkedin.com/jobs/view/3003/")
    _add_review_task(j1, method="career", target_url="https://boards.greenhouse.io/acme/jobs/1")
    _add_review_task(j2, method="career", target_url="https://jobs.lever.co/beta/2")
    _add_review_task(j3, method="linkedin", target_url="https://www.linkedin.com/jobs/view/3003/")

    spawned = []

    def fake_spawn(kind, cmd, cwd, env, dry, args):
        lane = args["lane"]
        run_id = f"run-{lane}"
        spawned.append((lane, args["job_ids"], run_id))
        return {"run_id": run_id, "kind": kind, "dry_run": dry, "pid": 1234}

    monkeypatch.setattr(core, "spawn", fake_spawn)

    client = TestClient(api.create_app())
    resp = client.post(
        "/api/v1/review/actions",
        headers=H,
        json={"action": "retry", "job_ids": [j1, j2, j3], "dry_run": True},
    )
    assert resp.status_code == 200
    body = resp.json()

    assert set(body["done"]) == {j1, j2, j3}
    assert body["skipped"] == []
    assert body["run_id"] == "run-board"
    assert body["run_ids"] == ["run-board", "run-career-1", "run-career-2"]
    assert [lane["lane"] for lane in body["lanes"]] == ["board", "career-1", "career-2"]
    assert [lane["run_id"] for lane in body["lanes"]] == ["run-board", "run-career-1", "run-career-2"]
    assert body["job_run_ids"] == {
        str(j1): "run-career-1",
        str(j2): "run-career-2",
        str(j3): "run-board",
    }
    assert len(spawned) == 3
    assert review_inbox.items() == []


def test_review_retry_single_lane_forwards_job_run_ids(isolated_env, monkeypatch):
    j1 = _add_job(4, url="https://boards.greenhouse.io/acme/jobs/4", apply_url="https://boards.greenhouse.io/acme/jobs/4")
    _add_review_task(j1, method="career", target_url="https://boards.greenhouse.io/acme/jobs/4")

    monkeypatch.setattr(
        core,
        "spawn",
        lambda kind, cmd, cwd, env, dry, args: {"run_id": f"run-{args['lane']}", "kind": kind, "dry_run": dry, "pid": 1234},
    )

    client = TestClient(api.create_app())
    resp = client.post(
        "/api/v1/review/actions",
        headers=H,
        json={"action": "retry", "job_ids": [j1], "dry_run": True},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["done"] == [j1]
    assert body["skipped"] == []
    assert body["run_id"] == "run-career-1"
    assert body["job_run_ids"] == {str(j1): "run-career-1"}

