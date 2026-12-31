"""TDD tests for Bug_list_2_1.pdf (R15):
1. Bug 1: review_inbox.act('retry', ..., dry_run=True) passes fresh_preview=True so 24h preview cooldown does not block explicit retries.
2. Scenario 1: work_auth resolves unambiguous city-only job locations (London -> UK, Bangalore -> India) and infers Yes/No from profile country when work_auth is empty.
3. Scenario 2: POST /api/v1/review/confirm-email triggers apply_confirm.reconcile (read-only Gmail check).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

HUB_DIR = Path(__file__).resolve().parents[1] / "hub"
if str(HUB_DIR) not in sys.path:
    sys.path.insert(0, str(HUB_DIR))

import api as hub_api
import career_apply_decide
import core
import review_inbox
import selected_apply


@pytest.fixture
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "hub.db")
    with core.db():
        pass
    return tmp_path / "hub.db"


def _seed_job(job_id: int, status: str = "scored", title: str = "DevOps Engineer", company: str = "Acme") -> None:
    with core.db() as db:
        db.execute(
            "INSERT INTO jobs(id, title, company, url, apply_url, status, location, apply_type, updated_at) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (job_id, title, company, f"https://example.com/job/{job_id}", f"https://example.com/job/{job_id}",
             status, "Remote", "external", core.now_iso()),
        )


def test_retry_dry_run_passes_fresh_preview(tmp_db, monkeypatch):
    _seed_job(101, status="needs_review")
    captured = {}

    def fake_enqueue(profile, ids, dry, fresh_preview=False, owner_retry=False):
        captured["ids"] = list(ids)
        captured["dry"] = dry
        captured["fresh_preview"] = fresh_preview
        captured["owner_retry"] = owner_retry
        return {"routes": [{"job_id": jid} for jid in ids], "skipped": [], "run_id": "run-test-1"}

    monkeypatch.setattr(core, "load_profile", lambda: {"safety": {"dry_run_default": True}})
    monkeypatch.setattr(selected_apply, "enqueue", fake_enqueue)

    res = review_inbox.act("retry", [101], dry_run=True)
    assert res["done"] == [101]
    assert res["run_id"] == "run-test-1"
    assert captured["dry"] is True
    assert captured["fresh_preview"] is True
    assert captured["owner_retry"] is True


def test_retry_live_never_passes_fresh_preview(tmp_db, monkeypatch):
    _seed_job(102, status="needs_review")
    captured = {}

    def fake_enqueue(profile, ids, dry, fresh_preview=False, owner_retry=False):
        captured["dry"] = dry
        captured["fresh_preview"] = fresh_preview
        captured["owner_retry"] = owner_retry
        return {"routes": [{"job_id": jid} for jid in ids], "skipped": [], "run_id": "run-test-2"}

    monkeypatch.setattr(core, "load_profile", lambda: {"safety": {"dry_run_default": False}})
    monkeypatch.setattr(selected_apply, "enqueue", fake_enqueue)

    res = review_inbox.act("retry", [102], dry_run=False)
    assert res["done"] == [102]
    assert captured["dry"] is False
    assert captured["fresh_preview"] is False
    assert captured["owner_retry"] is True


def test_retry_still_skips_form_unconfirmed(tmp_db, monkeypatch):
    _seed_job(103, status="form_unconfirmed")
    monkeypatch.setattr(core, "load_profile", lambda: {"safety": {"dry_run_default": True}})
    res = review_inbox.act("retry", [103], dry_run=True)
    assert res["done"] == []
    assert len(res["skipped"]) == 1
    reason = res["skipped"][0]["reason"]
    assert "may already have sent" in reason.lower() and "Not sent" in reason, reason  # B45 plain wording


@pytest.mark.parametrize(
    "location, work_auth, expected",
    [
        ("London", "Yes", "No"),
        ("London, Hybrid", "Yes", "No"),
        ("London", None, "No"),
        ("Bangalore", None, "Yes"),
        ("Pune, India", None, "Yes"),
        ("Orléans", "Yes", "No"),
        ("Dublin, CA", "Yes", None),   # changed on purpose (contract 10.3): the country is not certain -> asked, no global Yes
        ("Dublin, CA", None, None),    # state suffix blocks Ireland guess -> stays unresolved
        ("London, ON", None, None),    # province suffix blocks UK guess -> stays unresolved
        ("Cambridge, MA", None, None), # state suffix blocks UK guess -> stays unresolved
        ("Remote", None, None),
    ],
)
def test_work_auth_city_locations_and_country_fallback(location, work_auth, expected):
    field = {
        "kind": "select",
        "label": "Are you authorized to work in the country you are applying to work in?*",
        "required": True,
        "options": [{"text": "Yes", "value": "yes"}, {"text": "No", "value": "no"}],
    }
    # "No" outside his own country is the owner's rule (contract 10.3)
    facts = {"country": "India", "nationality": "Indian", "work_auth": work_auth,
             "answer_rules": {"sponsorship_needed_outside_authorized_countries": True}}
    action, val, _note = career_apply_decide.decide(field, facts, {"location": location})
    if expected is None:
        assert action == "unresolved"
    else:
        assert action == "select"
        assert field["options"][val]["text"] == expected


def test_confirm_email_endpoint_calls_reconcile(monkeypatch):
    token = "t" * 32
    monkeypatch.setenv("JOBHUB_API_TOKEN", token)
    monkeypatch.setattr(core, "load_profile", lambda: {"applicant": {"email": "me@example.com"}})
    fake_result = {"checked": 2, "confirmed": [42], "skipped": 1}

    with patch("apply_confirm.reconcile", return_value=fake_result) as mock_reconcile:
        app = hub_api.create_app()
        client = TestClient(app)
        resp = client.post("/api/v1/review/confirm-email", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        assert resp.json() == fake_result
        mock_reconcile.assert_called_once()
