"""Regression tests for R-07: applicant.resume_path must stay inside core.ROOT / 'data' and end in .pdf."""
import os
import sys
from pathlib import Path

import pymupdf
import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hub"))
TOKEN = "t" * 40
os.environ["JOBHUB_API_TOKEN"] = TOKEN
os.environ.setdefault("JOBHUB_SCHEDULER", "0")
os.environ.setdefault("JOBHUB_CAREEROPS", "0")

from fastapi.testclient import TestClient  # noqa: E402

import api  # noqa: E402
import core  # noqa: E402
import resume  # noqa: E402

H = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def tmp_profile(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "hub.db")
    monkeypatch.setattr(core, "RUNS", tmp_path)
    monkeypatch.setenv("JOBHUB_SMART_STORE", str(tmp_path / "qdrant"))
    monkeypatch.setenv("JOBHUB_SMART_ANSWERS", "0")
    (tmp_path / "data").mkdir()
    (tmp_path / "secrets").mkdir()
    src = (Path(__file__).resolve().parent.parent / "profile.example.yaml").read_text(encoding="utf-8")
    src = src.replace("/app/data/resume.pdf", str(tmp_path / "data" / "resume.pdf"))
    p = tmp_path / "profile.yaml"
    p.write_text(src, encoding="utf-8")
    monkeypatch.setenv("JOBHUB_PROFILE", str(p))
    monkeypatch.setattr(core, "PROFILE_PATH", p)
    monkeypatch.setattr(core, "SECRETS", tmp_path / "secrets")
    monkeypatch.setattr(core, "ROOT", tmp_path)
    return p


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(api, "lockout", api._Lockout())
    return TestClient(api.create_app())


def _pdf(text: str = "Sample resume content " * 20) -> bytes:
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((72, 72), text)
        return doc.tobytes()


def test_patch_and_put_outside_data_rejected_without_changing_profile(client, tmp_profile, tmp_path):
    original = core.load_profile()["applicant"]["resume_path"]
    outside = str(tmp_path / "outside.pdf")

    r_patch = client.patch("/api/v1/profile", headers=H, json={"applicant": {"resume_path": outside}})
    assert r_patch.status_code == 422
    assert core.load_profile()["applicant"]["resume_path"] == original

    prof = core.load_profile()
    prof["applicant"]["resume_path"] = outside
    r_put = client.put(
        "/api/v1/profile",
        headers={**H, "content-type": "application/x-yaml"},
        content=yaml.safe_dump(prof, sort_keys=False),
    )
    assert r_put.status_code == 422
    assert core.load_profile()["applicant"]["resume_path"] == original


def test_patch_inside_data_not_pdf_rejected_and_empty_allowed(client, tmp_profile, tmp_path):
    original = core.load_profile()["applicant"]["resume_path"]
    non_pdf = str(tmp_path / "data" / "notes.txt")

    r_bad = client.patch("/api/v1/profile", headers=H, json={"applicant": {"resume_path": non_pdf}})
    assert r_bad.status_code == 422
    assert core.load_profile()["applicant"]["resume_path"] == original

    r_empty = client.patch("/api/v1/profile", headers=H, json={"applicant": {"resume_path": ""}})
    assert r_empty.status_code == 200
    assert core.load_profile()["applicant"]["resume_path"] == ""


def test_existing_profile_with_outside_path_refused_on_download_and_upload(client, tmp_profile, tmp_path):
    victim = tmp_path / "outside.pdf"
    victim.write_bytes(b"ORIGINAL-CONTENT")
    prof = core.load_profile()
    prof["applicant"]["resume_path"] = str(victim)
    tmp_profile.write_text(yaml.safe_dump(prof, sort_keys=False), encoding="utf-8")

    r_get = client.get("/api/v1/resume/file", headers=H)
    assert r_get.status_code == 422
    assert b"ORIGINAL-CONTENT" not in r_get.content

    r_post = client.post(
        "/api/v1/resume?update_profile=false",
        headers=H,
        files={"file": ("r.pdf", _pdf(), "application/pdf")},
    )
    assert r_post.status_code == 422
    assert victim.read_bytes() == b"ORIGINAL-CONTENT"

    with pytest.raises(ValueError):
        resume.save_upload(core.load_profile(), _pdf(), "r.pdf")
    assert victim.read_bytes() == b"ORIGINAL-CONTENT"


def test_normal_upload_and_download_inside_data_work(client, tmp_profile, tmp_path):
    data = _pdf("Asha Rao resume text " * 20)
    r_post = client.post(
        "/api/v1/resume?update_profile=false",
        headers=H,
        files={"file": ("resume.pdf", data, "application/pdf")},
    )
    assert r_post.status_code == 200, r_post.text
    assert (tmp_path / "data" / "resume.pdf").read_bytes() == data

    r_get = client.get("/api/v1/resume/file", headers=H)
    assert r_get.status_code == 200
    assert r_get.content == data


def test_traversal_absolute_secret_and_symlink_refused(client, tmp_profile, tmp_path):
    secret = tmp_path / "secrets" / "gmail_app_password"
    secret.write_text("SECRET-VALUE", encoding="utf-8")

    traversal_secret = str(tmp_path / "data" / ".." / "secrets" / "gmail_app_password")
    traversal_pdf = str(tmp_path / "data" / ".." / "outside.pdf")

    for bad_path in (str(secret), traversal_secret, traversal_pdf):
        r = client.patch("/api/v1/profile", headers=H, json={"applicant": {"resume_path": bad_path}})
        assert r.status_code == 422, f"expected 422 for {bad_path}, got {r.status_code}"

    link = tmp_path / "data" / "symlink_resume.pdf"
    try:
        link.symlink_to(secret)
    except OSError:
        pytest.skip("symlinks cannot be created in this Windows environment")

    r_sym = client.patch("/api/v1/profile", headers=H, json={"applicant": {"resume_path": str(link)}})
    assert r_sym.status_code == 422

    prof = core.load_profile()
    prof["applicant"]["resume_path"] = str(link)
    tmp_profile.write_text(yaml.safe_dump(prof, sort_keys=False), encoding="utf-8")
    r_get = client.get("/api/v1/resume/file", headers=H)
    assert r_get.status_code == 422
    assert b"SECRET-VALUE" not in r_get.content


def test_old_outside_path_does_not_block_unrelated_edits_but_is_never_served(client, tmp_profile, tmp_path):
    """An older profile may hold a resume path outside data/. Editing other fields still works; the resume routes
    still refuse that path, and changing it to another outside path is still refused."""
    secret = tmp_path / "secrets" / "token.pdf"
    secret.write_bytes(b"%PDF-1.4 not a resume")
    data = yaml.safe_load(tmp_profile.read_text(encoding="utf-8"))
    data["applicant"]["resume_path"] = str(secret)
    tmp_profile.write_text(yaml.safe_dump(data), encoding="utf-8")

    r = client.patch("/api/v1/profile", headers=H, json={"applicant": {"name": "Updated Candidate"}})
    assert r.status_code == 200, r.text
    assert core.load_profile()["applicant"]["name"] == "Updated Candidate"
    assert client.get("/api/v1/resume/file", headers=H).status_code == 422

    r = client.patch("/api/v1/profile", headers=H, json={"applicant": {"resume_path": str(tmp_path / "other.pdf")}})
    assert r.status_code == 422
    assert core.load_profile()["applicant"]["resume_path"] == str(secret)
