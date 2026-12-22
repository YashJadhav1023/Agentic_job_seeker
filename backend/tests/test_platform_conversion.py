"""Use only locally generated SQLite data, never external job pages."""
import json

import pytest
from fastapi.testclient import TestClient

import core
import naukri_routes
import review_inbox

POST = "https://www.naukri.com/job-listings-devops-engineer-acme-pune-081226048920"
ROOT = "/api/v1/conversion"


@pytest.fixture
def client(monkeypatch):
    import api
    key = "x" * 42
    monkeypatch.setenv("JOBHUB_API_TOKEN", key)
    monkeypatch.setattr(api, "lockout", api._Lockout(max_fail=5, window=60, ban=60))
    return TestClient(api.create_app(), headers={"Authorization": f"Bearer {key}"})


def job(source="naukri", status="blocked", url=POST):
    with core.db() as db:
        return db.execute("INSERT INTO jobs(source,status,url,title,company) VALUES(?,?,?,'SRE','Acme')",
                          (source, status, url)).lastrowid


def offer(jid, suffix, method="naukri", state="needs_review", raw=None):
    with core.db() as db:
        data = json.dumps(naukri_routes.handoff(POST)) if raw is None else raw
        return db.execute("INSERT INTO application_tasks(batch_id,job_id,method,target_url,dry_run,state,"
                          "previous_status,created_at,updated_at,result) VALUES(?,?,?,?,1,?,'scored','','',?)",
                          (suffix, jid, method, POST, state, data)).lastrowid


def test_contract_requires_auth_and_returns_no_private_data(client):
    assert client.get(ROOT, headers={"Authorization": ""}).status_code == 401
    assert client.post(ROOT+"/opened", headers={"Authorization": ""}, json={}).status_code == 401
    data = client.get(ROOT).json()
    assert data["platforms"] == []
    assert data["phone"]["completion_pct"] is None
    assert data["phone"]["offered"] == 0


def test_distinct_jobs_attempts_and_owner_confirmation(client):
    jid = job()
    first = offer(jid, "first", state="cancelled")
    current = offer(jid, "latest")
    second = job(url=POST+"2")
    offer(second, "skipped")
    job("Naukri", "applied", POST+"3")
    job("linkedin", "emailed", "https://example.test/1")
    job("linkedin", "applied", "https://example.test/2")
    assert client.post(ROOT+"/opened", json={"task_id": first}).status_code == 409
    for _ in range(2):
        assert client.post(ROOT+"/opened", json={"task_id": current}).status_code == 200
    before = client.get(ROOT).json()
    assert before["phone"] == {"offered": 2, "opened": 1, "confirmed": 0, "completion_pct": 0}
    assert review_inbox.act("skip", [second])["done"] == [second]
    assert review_inbox.act("mark_applied", [jid])["done"] == [jid]
    assert review_inbox.act("mark_applied", [jid])["done"] == []
    after = client.get(ROOT).json()
    assert after["phone"] == {"offered": 2, "opened": 1, "confirmed": 1, "completion_pct": 50}
    rows = {r["source"]: r for r in after["platforms"]}
    assert rows["naukri"] == dict(source="naukri", jobs=3, applied=2, applied_pct=66.7)
    assert rows["linkedin"] == dict(source="linkedin", jobs=2, applied=1, applied_pct=50)
    assert POST not in json.dumps(after) and "Acme" not in json.dumps(after)


def test_confirmation_without_launch_and_false_positives(client):
    jid = job()
    offer(jid, "manual")
    assert review_inbox.act("mark_applied", [jid])["done"] == [jid]
    bogus = job(url=POST+"2")
    for idx, raw in enumerate(("not JSON", "[]", "{}", '{"reason_code":"apply_yourself","submission_attempted":true}')):
        offer(bogus, str(idx), raw=raw)
    offer(job(url="https://example.test/3"), "wrong_host")
    other = offer(job(url=POST+"3"), "not_naukri", method="career")
    assert client.post(ROOT+"/opened", json={"task_id": other}).status_code == 409
    assert client.get(ROOT).json()["phone"] == dict(offered=1, opened=0, confirmed=1, completion_pct=100)
    for invalid in (-1, True, 1.9, None, "1", 2**80):
        assert client.post(ROOT+"/opened", json={"task_id":invalid}).status_code == 422


def test_unavailable_login_and_captcha_cards_are_not_phone_offers(client):
    first = offer(job(), "signed-out", state="login_required")
    second = offer(job(url=POST+"2"), "challenge", raw=json.dumps(
        {**naukri_routes.handoff(POST), "status": "captcha"}))
    assert all("handoff_url" not in r for r in review_inbox.items())
    assert client.get(ROOT).json()["phone"]["offered"] == 0
    for task in (first, second):
        assert client.post(ROOT+"/opened", json={"task_id":task}).status_code == 409


def test_later_employer_application_does_not_confirm_earlier_phone_offer(client):
    jid = job()
    offer(jid, "manual")
    offer(jid, "later", method="career", raw="{}")
    review_inbox.act("mark_applied", [jid])
    phone = client.get(ROOT).json()["phone"]
    assert phone["offered"] == 1 and phone["confirmed"] == 0
