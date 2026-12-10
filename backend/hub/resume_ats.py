"""Read-only PDF text and keyword coverage checks for the mobile resume checker."""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

MAX_BYTES = 5 * 1024 * 1024


def _normalize(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def parse_keywords(value) -> list[str]:
    if isinstance(value, str):
        value = re.split(r"[,;\n]+", value)
    if not isinstance(value, list) or any(not isinstance(v, str) for v in value):
        raise ValueError("Enter job keywords separated by commas or new lines.")
    result = []
    seen = set()
    for item in value:
        item = " ".join(item.split())
        normalized = _normalize(item)
        if not normalized or normalized in seen:
            continue
        if len(item) > 100:
            raise ValueError("Each keyword must be 100 characters or fewer.")
        result.append(item)
        seen.add(normalized)
    if len(result) > 100:
        raise ValueError("Enter at most 100 keywords.")
    return result


def saved_bytes(profile: dict) -> bytes:
    path = Path((profile.get("applicant") or {}).get("resume_path") or "__no_resume__")
    if not path.is_file():
        raise ValueError("No saved resume. Upload a PDF first.")
    with path.open("rb") as f:
        data = f.read(MAX_BYTES + 1)
    return data


def analyze(data: bytes, keywords: list[str], *, fallback_keywords: list[str] | None = None) -> dict:
    import pymupdf

    if len(data) > MAX_BYTES:
        raise ValueError("Resume must be 5 MB or smaller.")
    if not data.startswith(b"%PDF-"):
        raise ValueError("Choose a valid PDF resume.")
    try:
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            if doc.needs_pass:
                raise ValueError("Choose a PDF without password protection.")
            pages = len(doc)
            text = "\n".join(page.get_text() for page in doc)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("This PDF could not be opened. Choose a readable PDF.") from exc
    normalized = _normalize(text)

    def present(keyword: str) -> bool:
        # Avoid false positives such as Java in JavaScript, or Go in Google.
        return bool(re.search(r"(?<!\w)" + re.escape(_normalize(keyword)) + r"(?!\w)", normalized))

    if not keywords and fallback_keywords:
        keywords = [k for k in fallback_keywords if present(k)][:4]
    matched = [k for k in keywords if present(k)]
    missing = [k for k in keywords if k not in matched]
    readable = any(c.isalnum() for c in normalized)
    return {
        "valid": readable and not missing,
        "readable": readable,
        "pages": pages,
        "chars": len(text),
        "extractor": "pymupdf",
        "matched_keywords": matched,
        "verified_keywords": matched,
        "missing_keywords": missing,
        "keyword_coverage_pct": round(100 * len(matched) / len(keywords)) if readable and keywords else None,
        "note": "Keyword coverage measures extractable PDF text, not an employer's ATS score or hiring eligibility.",
    }
