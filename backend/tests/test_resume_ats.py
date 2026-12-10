import pymupdf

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
    (tmp_path / "resume.pdf").write_bytes(saved)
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
    assert (tmp_path / "resume.pdf").read_bytes() == saved
    assert tmp_profile.read_bytes() == profile_before


def test_invalid_pdf_missing_keywords_and_auth(client, tmp_profile):
    assert client.post("/api/v1/resume/ats", data={"keywords": "Python"}).status_code == 401
    assert client.post("/api/v1/resume/ats", headers=H, data={"keywords": " , "}).status_code == 422
    assert client.post("/api/v1/resume/ats", headers=H, data={"keywords": "Python"}).status_code == 422
    assert client.post("/api/v1/resume/ats", headers=H, data={"keywords": "Python"},
                       files={"file": ("broken.pdf", b"%PDF-1.4 invalid", "application/pdf")}).status_code == 422
