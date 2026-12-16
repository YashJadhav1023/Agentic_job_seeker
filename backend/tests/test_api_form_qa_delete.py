import pytest
import yaml
from fastapi.testclient import TestClient

import api
import core
import form_qa
import smart_memory


@pytest.fixture
def client(tmp_path, monkeypatch):
    token = "test-token-" + "x" * 40
    monkeypatch.setenv("JOBHUB_API_TOKEN", token)
    monkeypatch.setattr(api, "lockout", api._Lockout(max_fail=3, window=60, ban=60))
    path = tmp_path / "profile.yaml"
    path.write_text(yaml.safe_dump({"smart_answers": {"enabled": False}}), encoding="utf-8")
    monkeypatch.setattr(core, "PROFILE_PATH", path)
    return TestClient(api.create_app(), headers={"Authorization": f"Bearer {token}"})


def test_delete_form_question_removes_sqlite_and_memory(client, monkeypatch):
    removed = []
    monkeypatch.setattr(smart_memory, "remove_answer", lambda qkey, *a, **kw: removed.append(qkey))
    form_qa.remember("Highest education qualification", "Bachelor's")
    row = form_qa.all_questions()[0]
    response = client.delete(f"/api/v1/form-questions/{row['id']}")
    assert response.status_code == 200
    assert response.json() == {"deleted": True}
    assert form_qa.all_questions() == []
    assert form_qa.answers() == {}
    assert removed == [row["qkey"]]
    assert client.delete(f"/api/v1/form-questions/{row['id']}").json() == {"deleted": False}
    assert removed == [row["qkey"]]


def test_delete_missing_question_returns_false(client, monkeypatch):
    monkeypatch.setattr(smart_memory, "remove_answer", lambda *a, **kw: pytest.fail("nothing to remove"))
    response = client.delete("/api/v1/form-questions/999")
    assert response.status_code == 200
    assert response.json() == {"deleted": False}


def test_delete_requires_authentication(client, monkeypatch):
    form_qa.remember("Highest education qualification", "Bachelor's")
    qid = form_qa.all_questions()[0]["id"]
    monkeypatch.setattr(smart_memory, "remove_answer", lambda *a, **kw: pytest.fail("unauthorized removal"))
    response = client.delete(f"/api/v1/form-questions/{qid}", headers={"Authorization": "Bearer wrong"})
    assert response.status_code == 401
    assert len(form_qa.all_questions()) == 1


@pytest.mark.parametrize("qid", [0, -1, 9223372036854775808])
def test_delete_invalid_id(client, qid):
    assert client.delete(f"/api/v1/form-questions/{qid}").status_code == 422


def test_delete_still_removes_authoritative_row_if_memory_unavailable(client, monkeypatch):
    form_qa.remember("Highest education qualification", "Bachelor's")
    row = form_qa.all_questions()[0]
    def unavailable(*a, **kw):
        raise RuntimeError("index unavailable")
    monkeypatch.setattr(smart_memory, "remove_answer", unavailable)
    assert client.delete(f"/api/v1/form-questions/{row['id']}").json() == {"deleted": True}
    assert not form_qa.all_questions()
