import pymupdf
import pytest

import resume_ats
from test_api import H, client, tmp_profile


def pdf(*pages):
    with pymupdf.open() as doc:
        for text in pages:
            page = doc.new_page()
            if text:
                page.insert_text((72, 72), text)
        return doc.tobytes()


def test_multpage_case_insensitive_keywords_and_gaps():
    out = resume_ats.analyze(pdf("Python JavaScript", "Terraform and C++"), ["python", "Java", "Terraform", "C++"])
    assert out["pages"] == 2
    assert out["readable"]
    assert out["matched_keywords"] == ["python", "Terraform", "C++"]
    assert out["missing_keywords"] == ["Java"]
    assert out["keyword_coverage_pct"] == 75


def test_image_only_pdf_has_no_numeric_match():
    out = resume_ats.analyze(pdf(""), ["Python"])
    assert not out["readable"]
    assert out["keyword_coverage_pct"] is None


def test_saved_and_temporary_upload_are_read_only(client, tmp_profile, tmp_path):
    saved = pdf("Python", "Docker")
    (tmp_path / "data" / "resume.pdf").write_bytes(saved)
    profile_before = tmp_profile.read_bytes()
    out = client.post("/api/v1/resume/ats", headers=H, data={"keywords": "python, docker"})
    assert out.status_code == 200, out.text
    assert out.json()["source"] == "saved"
    assert out.json()["keyword_coverage_pct"] == 100
    out = client.post("/api/v1/resume/ats", headers=H, data={"keywords": "AWS, Python"},
                      files={"file": ("other.pdf", pdf("AWS"), "application/pdf")})
    assert out.status_code == 200, out.text
    assert out.json()["source"] == "upload"
    assert out.json()["keyword_coverage_pct"] == 50
    assert (tmp_path / "data" / "resume.pdf").read_bytes() == saved
    assert tmp_profile.read_bytes() == profile_before


def test_invalid_pdf_missing_keywords_and_auth(client, tmp_profile):
    assert client.post("/api/v1/resume/ats", data={"keywords": "Python"}).status_code == 401
    assert client.post("/api/v1/resume/ats", headers=H, data={"keywords": " , "}).status_code == 422
    assert client.post("/api/v1/resume/ats", headers=H, data={"keywords": "Python"}).status_code == 422
    assert client.post("/api/v1/resume/ats", headers=H, data={"keywords": "Python"},
                       files={"file": ("broken.pdf", b"%PDF-1.4 invalid", "application/pdf")}).status_code == 422


def test_aliases_dedupe_and_single_letter_ignored():
    out = resume_ats.analyze(pdf("Kubernetes Amazon Web Services GCP JavaScript Google"),
                             ["K8s", "KUBERNETES", "kubernetes", "AWS", "Google Cloud Platform", "a", "Java", "Go"])
    assert out["matched_keywords"] == ["K8s", "AWS", "Google Cloud Platform"]
    assert out["missing_keywords"] == ["Java", "Go"]
    assert out["keyword_coverage_pct"] == 60


def test_invalid_keywords_not_truncated(client, tmp_profile):
    for keywords in ("a", "a" * 300, "Python " + "a" * 300):
        r = client.post("/api/v1/resume/ats", headers=H, data={"keywords": keywords},
                        files={"file": ("cv.pdf", pdf("Python"), "application/pdf")})
        assert r.status_code == 422
    with pytest.raises(ValueError):
        resume_ats.parse_keywords(["a" * 300])


def test_invalid_replacement_preserves_bytes_metadata_history(client, tmp_profile, tmp_path, monkeypatch):
    import core
    import server
    from unittest.mock import Mock
    sync = Mock()
    update = Mock()
    monkeypatch.setattr(server, "sync_resume", sync)
    monkeypatch.setattr(server, "resume_to_profile", update)
    saved = pdf("Original resume")
    r = client.post("/api/v1/resume?update_profile=false", headers=H,
                    files={"file": ("original.pdf", saved, "application/pdf")})
    assert r.status_code == 200
    meta = core.kv_get("resume:meta")
    history = {f.name: f.read_bytes() for f in (tmp_path / "data/resumes").glob("*.pdf")}
    with pymupdf.open() as doc:
        doc.new_page()
        encrypted = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="owner", user_pw="user")
    for bad in (b"%PDF-1.4 invalid", encrypted, saved[:len(saved)//2]):
        r = client.post("/api/v1/resume?sync_naukri=true", headers=H,
                        files={"file": ("bad.pdf", bad, "application/pdf")})
        assert r.status_code == 422, r.text
        assert (tmp_path / "data" / "resume.pdf").read_bytes() == saved
        assert core.kv_get("resume:meta") == meta
        assert {f.name: f.read_bytes() for f in (tmp_path / "data/resumes").glob("*.pdf")} == history
    sync.assert_not_called()
    update.assert_not_called()


def test_valid_blank_pdf_can_be_saved_but_not_scored(client, tmp_profile):
    r = client.post("/api/v1/resume?update_profile=false", headers=H,
                    files={"file": ("scan.pdf", pdf(""), "application/pdf")})
    assert r.status_code == 200
    assert not r.json()["resume"]["readable"]
    assert client.post("/api/v1/resume/ats", headers=H, data={"keywords": "Python"}).json()["keyword_coverage_pct"] is None
