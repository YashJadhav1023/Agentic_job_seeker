"""Tests for Build 79: Document Vault (auto/ask/blocked tiers), API, extra-attachment detector, and cloud skill aliases."""
from __future__ import annotations

import io
import sys
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

HUB = Path(__file__).resolve().parent.parent / "hub"
if str(HUB) not in sys.path:
    sys.path.insert(0, str(HUB))

import api
import career_apply_browser as cab
import career_apply_decide as cad
import career_apply_fields as caf
import core
import documents
import screening_answers

MINIMAL_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"
MINIMAL_PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"


def _file_field(label: str, required: bool = True) -> dict:
    return {
        "kind": "file",
        "type": "file",
        "tag": "input",
        "label": label,
        "name": "doc",
        "id": "d",
        "required": required,
        "uploaded": False,
        "options": [],
        "i": "f1",
    }


def test_cloud_skill_aliases_match_saved_aws_gcp_azure():
    assert screening_answers.skill_question("How many years of experience in AWS Cloud") == "aws"
    assert screening_answers.skill_question("Years of experience with Amazon Web Services") == "aws"
    assert screening_answers.skill_question("How many years of experience in Google Cloud Platform") == "gcp"
    assert screening_answers.skill_question("Years of experience with Microsoft Azure") == "azure"
    facts = {"qa": {"skill experience years:aws": "1"}}
    assert screening_answers.verified_skill_years(facts, "aws") == 1.0


def test_vault_tiers_magic_bytes_and_api_crud(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "data" / "hub.db")
    (tmp_path / "data").mkdir(parents=True, exist_ok=True)
    tok = "t" * 40
    monkeypatch.setenv("JOBHUB_API_TOKEN", tok)
    app = api.create_app()
    client = TestClient(app)
    hdr = {"Authorization": f"Bearer {tok}"}

    # Listing returns all 3 tiers.
    r = client.get("/api/v1/documents", headers=hdr)
    assert r.status_code == 200
    by_type = {d["doc_type"]: d for d in r.json()["documents"]}
    assert by_type["cover_letter"]["tier"] == "auto"
    assert by_type["payslips"]["tier"] == "ask"
    assert by_type["pan"]["tier"] == "blocked"
    assert by_type["aadhaar"]["tier"] == "blocked"

    # KYC upload is strictly refused (403).
    r_kyc = client.post(
        "/api/v1/documents/pan",
        headers=hdr,
        files={"file": ("pan.pdf", io.BytesIO(MINIMAL_PDF), "application/pdf")},
    )
    assert r_kyc.status_code == 403

    # Mismatched magic bytes rejected (422).
    r_bad = client.post(
        "/api/v1/documents/cover_letter",
        headers=hdr,
        files={"file": ("cover.pdf", io.BytesIO(b"not a pdf"), "application/pdf")},
    )
    assert r_bad.status_code == 422

    # Valid auto-tier PDF & PNG uploads succeed.
    r_ok = client.post(
        "/api/v1/documents/cover_letter",
        headers=hdr,
        files={"file": ("My Cover.pdf", io.BytesIO(MINIMAL_PDF), "application/pdf")},
    )
    assert r_ok.status_code == 200 and r_ok.json()["document"]["exists"] is True

    r_photo = client.post(
        "/api/v1/documents/photo",
        headers=hdr,
        files={"file": ("headshot.png", io.BytesIO(MINIMAL_PNG), "image/png")},
    )
    assert r_photo.status_code == 200

    # Valid ask-tier PDF uploads cleanly too.
    r_pay = client.post(
        "/api/v1/documents/payslips",
        headers=hdr,
        files={"file": ("payslips.pdf", io.BytesIO(MINIMAL_PDF), "application/pdf")},
    )
    assert r_pay.status_code == 200

    # Download & delete work.
    r_dl = client.get("/api/v1/documents/cover_letter/file", headers=hdr)
    assert r_dl.status_code == 200 and r_dl.content == MINIMAL_PDF
    r_del = client.delete("/api/v1/documents/photo", headers=hdr)
    assert r_del.status_code == 200 and r_del.json()["deleted"] is True

    # Decision policy: auto attaches, ask requires explicit approval, kyc ALWAYS refused.
    vault = documents.vault_paths()
    assert cad.decide(_file_field("Upload Cover Letter *"), {"documents": vault, "qa": {}}, {}, None)[0] == "upload"
    assert cad.decide(_file_field("Last 3 months payslips *"), {"documents": vault, "qa": {}}, {}, None)[0] == "unresolved"
    assert cad.decide(
        _file_field("Last 3 months payslips *"),
        {"documents": vault, "_approved_docs": {"payslips"}, "qa": {}},
        {},
        None,
    )[0] == "upload"
    act_kyc, _, note_kyc = cad.decide(_file_field("Upload PAN Card *"), {"documents": vault, "qa": {}}, {}, None)
    assert act_kyc == "unresolved" and "KYC" in note_kyc

    # Non-file intents remain untouched (Degree / Passport text fields aren't stolen).
    assert caf.intent({"kind": "select", "label": "Degree *"}) == "degree"


def test_required_extra_documents_detector_catches_keka_style_button():
    from conftest import launch_chromium

    gen = launch_chromium()
    br = next(gen)
    ctx = br.new_context(viewport={"width": 1280, "height": 800})
    page = ctx.new_page()
    try:
        # Required custom upload widget with EMPTY hidden <input type="file"> (real Keka DOM) -> detected!
        page.set_content("""
        <html><body><form>
          <div>
            <label>Additional Documents *</label>
            <input type="file" hidden class="file-upload" data-field-identifier="additionalDocuments">
            <a class="file-upload-link">Add attachment 10MB max size (.pdf, .docx)</a>
          </div>
          <div>
            <label>Optional Portfolio</label>
            <button type="button">Add attachment</button>
          </div>
        </form></body></html>
        """)
        assert cab._required_extra_documents(page) == ["Additional Documents *"]

        # Optional Additional Documents (no '*') -> ignored!
        page.set_content("""
        <html><body><form>
          <div>
            <label>Additional Documents</label>
            <button type="button">Add attachment</button>
          </div>
        </form></body></html>
        """)
        assert cab._required_extra_documents(page) == []

        # Already attached PDF filename -> ignored!
        page.set_content("""
        <html><body><form>
          <div>
            <label>Additional Documents *</label>
            <span>certifications.pdf</span>
            <button type="button">Add attachment</button>
          </div>
        </form></body></html>
        """)
        assert cab._required_extra_documents(page) == []
    finally:
        ctx.close()
        try:
            next(gen)
        except StopIteration:
            pass
